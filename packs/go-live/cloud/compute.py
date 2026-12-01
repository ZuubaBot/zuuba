"""compute: what runs. Roles, the image registry, the way out of the private
network, the load balancer and the domain's names, the container cluster and
its services, functions, and incoming mail.

Each function looks first and makes only what is missing. rules.md gives the
reason behind each choice that looks odd.

Standard library only; runs on Python 3.9.
"""

import json
import os
import tempfile
import zipfile

import foundation
from client import Pending, Refused, j, pending, tags

MANAGED = "arn:aws:iam::aws:policy/"
CODE_HOST_TOKENS = "token.actions.githubusercontent.com"
MACHINE_IMAGE = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
NOT_READY_YET = ("InvalidParameterValue", "InvalidParameterValueException", "InvalidParameterException")

# What the exit machine runs on its first start. It is shell because that is
# what a new machine runs before anything else is installed on it. It forwards
# traffic for the private subnets and for nothing else.
EXIT_FIRST_BOOT = """#!/bin/bash
set -euxo pipefail
for attempt in 1 2 3 4 5; do dnf install -y iptables-services && break; sleep 15; done
echo 'net.ipv4.ip_forward = 1' >/etc/sysctl.d/90-exit.conf
sysctl --system
systemctl enable --now iptables
IFACE=$(ip route show default | awk '{print $5; exit}')
iptables -t nat -F POSTROUTING
%(rules)s
iptables -F FORWARD
iptables-save >/etc/sysconfig/iptables
# Forwarding is done. Security updates are best effort and must never fail the start.
set +e
dnf install -y dnf-automatic \\
  && sed -i -e 's/^upgrade_type.*/upgrade_type = security/' -e 's/^apply_updates.*/apply_updates = yes/' /etc/dnf/automatic.conf \\
  && systemctl enable --now dnf-automatic.timer
exit 0
"""
FORWARDS = ('[ "$(sysctl -n net.ipv4.ip_forward)" = 1 ] && iptables -t nat -S POSTROUTING | grep -q MASQUERADE '
            '&& grep -q MASQUERADE /etc/sysconfig/iptables && systemctl is-enabled -q iptables && echo ready')


# --- roles: who may do what ---

def trust(service):
    return {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": service},
                                                    "Action": "sts:AssumeRole"}]}


def allow(sid, actions, resources):
    return {"Sid": sid, "Effect": "Allow", "Action": actions, "Resource": resources}


def role(c, n, name, what, trusts, managed=(), may=None):
    """One role with exactly the rights listed here. Its rights are compared on
    every run, not only when it is made: a role written once and never checked
    again drifts from this file, and nobody notices until something is refused."""
    if c.look("iam", "get-role", "--role-name", name, missing=("NoSuchEntity",)) is None:
        c.change("create", "role %s: %s" % (name, what), "iam", "create-role", "--role-name", name,
                 "--assume-role-policy-document", j(trusts))
        attached = []
    else:
        attached = c.look("iam", "list-attached-role-policies", "--role-name", name)["AttachedPolicies"]
    for policy in managed:
        if MANAGED + policy not in [a["PolicyArn"] for a in attached]:
            c.change("create", "%s gets the cloud's standard rights %s" % (name, policy.split("/")[-1]),
                     "iam", "attach-role-policy", "--role-name", name, "--policy-arn", MANAGED + policy)
    if may:
        grant(c, name, name, may)
    return n.arn("iam", "role/" + name, region=False)


def grant(c, role_name, policy_name, statements):
    want = {"Version": "2012-10-17", "Statement": statements}
    have = c.look("iam", "get-role-policy", "--role-name", role_name, "--policy-name", policy_name,
                  missing=("NoSuchEntity",))
    if have and j(have.get("PolicyDocument")) == j(want):
        return
    c.change("change" if have else "create",
             "%s may: %s" % (role_name, ", ".join(st["Sid"] for st in statements)),
             "iam", "put-role-policy", "--role-name", role_name, "--policy-name", policy_name,
             "--policy-document", j(want))


def read_settings(n):
    return allow("ReadItsSettings", ["ssm:GetParameter", "ssm:GetParameters", "ssm:GetParametersByPath"],
                 n.arn("ssm", n.settings_path()))


def use_stores(s, names):
    out = []
    for name in names:
        bucket = "arn:aws:s3:::%s" % s["stores"][name]
        out.append(allow("Files%s" % name.title().replace("-", ""), ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
                         bucket + "/*"))
        out.append(allow("List%s" % name.title().replace("-", ""), ["s3:ListBucket"], bucket))
    return out


def roles(c, cfg, s, n):
    s["roles"] = {}
    services, functions = cfg.get("services", []), cfg.get("functions", [])
    if services:
        # The role the cluster itself uses to start a container: fetch the
        # image, write the first log lines, hand over the settings.
        s["roles"]["start"] = role(c, n, n.of("start"), "starts containers", trust("ecs-tasks.amazonaws.com"),
                                   managed=["service-role/AmazonECSTaskExecutionRolePolicy"],
                                   may=[allow("HandOverSettings", ["ssm:GetParameters"], n.arn("ssm", n.settings_path()))])
    for svc in services:
        logs_arn = n.arn("logs", "log-group:%s:*" % n.log_group(svc["name"]))
        may = [read_settings(n), allow("WriteItsLogs", ["logs:CreateLogStream", "logs:PutLogEvents"], logs_arn)]
        s["roles"][svc["name"]] = role(c, n, n.of(svc["name"]), "what the %s service may do" % svc["name"],
                                       trust("ecs-tasks.amazonaws.com"), may=may + use_stores(s, svc.get("storage", [])))
    for fn in functions:
        # One role for each function, with only what that function calls.
        may = [read_settings(n)] + use_stores(s, fn.get("storage", []))
        if cfg.get("email_in") and cfg["email_in"]["function"] == fn["name"]:
            may.append(allow("ReadReceivedMail", ["s3:GetObject"],
                             "arn:aws:s3:::%s/%s*" % (s["mail_store"], foundation.MAIL_PREFIX)))
        managed = ["service-role/AWSLambdaBasicExecutionRole"]
        if fn["reaches_database"]:
            managed.append("service-role/AWSLambdaVPCAccessExecutionRole")
        s["roles"][fn["name"]] = role(c, n, n.of(fn["name"]), "what the %s function may do" % fn["name"],
                                      trust("lambda.amazonaws.com"), managed=managed, may=may)
    if cfg.get("deploy"):
        release_role(c, cfg, s, n)


def release_role(c, cfg, s, n):
    """Releases are started from the code host with access that lasts minutes
    and is good for one repository and one branch. No stored key exists to leak."""
    provider = n.arn("iam", "oidc-provider/" + CODE_HOST_TOKENS, region=False)
    if c.look("iam", "get-open-id-connect-provider", "--open-id-connect-provider-arn", provider,
              missing=("NoSuchEntity",)) is None and not pending(provider):
        c.change("create", "trust in the code host's short-lived sign-in (one for the whole account)",
                 "iam", "create-open-id-connect-provider", "--url", "https://" + CODE_HOST_TOKENS,
                 "--client-id-list", "sts.amazonaws.com")
    dep = cfg["deploy"]
    trusts = {"Version": "2012-10-17", "Statement": [{
        "Effect": "Allow", "Principal": {"Federated": provider}, "Action": "sts:AssumeRoleWithWebIdentity",
        "Condition": {"StringEquals": {
            CODE_HOST_TOKENS + ":aud": "sts.amazonaws.com",
            # What the code host calls this repository and branch when it signs
            # in. A newer repository is named with numbers as well: then the
            # configuration gives the whole subject, read from the code host.
            CODE_HOST_TOKENS + ":sub": dep.get("subject") or "repo:%s:ref:refs/heads/%s"
            % (dep["repository"], dep["branch"])}}}]}
    may = [allow("SignInToTheRegistry", ["ecr:GetAuthorizationToken"], "*")]
    if cfg.get("services"):
        may += [
            allow("PushImages", ["ecr:BatchCheckLayerAvailability", "ecr:GetDownloadUrlForLayer", "ecr:BatchGetImage",
                                 "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:CompleteLayerUpload",
                                 "ecr:PutImage", "ecr:DescribeRepositories", "ecr:DescribeImages"],
                  [n.arn("ecr", "repository/" + n.repository(svc["name"])) for svc in cfg["services"]]),
            allow("ReleaseContainers", ["ecs:RegisterTaskDefinition", "ecs:DescribeTaskDefinition",
                                        "ecs:DeregisterTaskDefinition", "ecs:DescribeServices", "ecs:UpdateService",
                                        "ecs:DescribeTasks", "ecs:ListTasks", "ecs:RunTask", "ecs:StopTask",
                                        "ecs:DescribeClusters"], "*"),
            allow("HandRolesToContainers", ["iam:PassRole"],
                  [s["roles"]["start"]] + [s["roles"][svc["name"]] for svc in cfg["services"]])]
    if cfg.get("functions"):
        may.append(allow("ReleaseFunctions", ["lambda:GetFunction", "lambda:GetFunctionConfiguration",
                                              "lambda:UpdateFunctionCode", "lambda:UpdateFunctionConfiguration",
                                              "lambda:PublishVersion"], n.arn("lambda", "function:%s-*" % n.base)))
    may.append(read_settings(n))
    s["roles"]["release"] = role(c, n, n.of("release"), "releases from %s, branch %s, and nothing else"
                                 % (dep["repository"], dep["branch"]), trusts, may=may)


def database_password_rights(c, cfg, s, n):
    """Once the database exists: let what connects to it read its password,
    which only the cloud's secret store holds."""
    secret = (s.get("database_facts") or {}).get("password_secret")
    if not secret:
        return
    who = [svc["name"] for svc in cfg.get("services", []) if svc.get("database_pool")]
    who += [fn["name"] for fn in cfg.get("functions", []) if fn["reaches_database"]]
    for name in who:
        grant(c, n.of(name), n.of(name) + "-database-password",
              [allow("ReadTheDatabasePassword", ["secretsmanager:GetSecretValue"], secret)])


# --- the image registry ---

def registry(c, cfg, s, n):
    s["images"] = {}
    for svc in cfg.get("services", []):
        name = n.repository(svc["name"])
        found = c.look("ecr", "describe-repositories", "--repository-names", name,
                       missing=("RepositoryNotFoundException",))
        if found is not None:
            s["images"][svc["name"]] = found["repositories"][0]["repositoryUri"]
        else:
            s["images"][svc["name"]] = c.change(
                "create", "image registry %s" % name, "ecr", "create-repository", "--repository-name", name,
                bills="only by the images kept in it")["repository"]["repositoryUri"]
        keep = {"rules": [{"rulePriority": 1, "description": "keep the newest %d" % svc["keep_images"],
                           "selection": {"tagStatus": "any", "countType": "imageCountMoreThan",
                                         "countNumber": svc["keep_images"]}, "action": {"type": "expire"}}]}
        c.change("ensure", "%s keeps its newest %d images" % (name, svc["keep_images"]), "ecr", "put-lifecycle-policy",
                 "--repository-name", name, "--lifecycle-policy-text", j(keep))


# --- small machines the project owns: the exit and the operator's door ---

def machine(c, s, n, key, what, size, subnet, public, bills, first_boot=None):
    """One small machine with no key and no way to sign in from outside. It is
    reached only through the cloud's own session service."""
    name = n.of(key)
    role(c, n, name, what, trust("ec2.amazonaws.com"), managed=["AmazonSSMManagedInstanceCore"])
    if c.look("iam", "get-instance-profile", "--instance-profile-name", name, missing=("NoSuchEntity",)) is None:
        c.change("create", "the %s's identity" % what, "iam", "create-instance-profile",
                 "--instance-profile-name", name)
        c.change("create", "that identity uses role %s" % name, "iam", "add-role-to-instance-profile",
                 "--instance-profile-name", name, "--role-name", name)
    # A failed look here must stop the run: read as "none", it would start a second machine.
    found = c.look("ec2", "describe-instances", "--filters", "Name=tag:Name,Values=%s" % name,
                   "Name=instance-state-name,Values=pending,running,stopping,stopped")
    have = [i for r in (found or {}).get("Reservations", []) for i in r["Instances"]]
    if have:
        instance = have[0]["InstanceId"]
        if have[0]["State"]["Name"] in ("stopping", "stopped"):
            c.change("change", "start the stopped %s" % what, "ec2", "start-instances", "--instance-ids", instance,
                     bills=bills)
    else:
        image = c.look("ssm", "get-parameter", "--name", MACHINE_IMAGE)
        image = image["Parameter"]["Value"] if image else Pending("<the newest standard machine image>")
        extra = []
        if first_boot and c.apply:
            fd, path = tempfile.mkstemp(prefix="first-boot-", suffix=".sh")
            with os.fdopen(fd, "w") as fh:
                fh.write(first_boot)
            extra = ["--user-data", "file://" + path]
        elif first_boot:
            extra = ["--user-data", "file://<the first-start script in compute.py>"]
        instance = c.change(
            "create", "%s %s (%s)" % (what, name, size), "ec2", "run-instances", "--image-id", image,
            "--instance-type", size, "--network-interfaces",
            "DeviceIndex=0,SubnetId=%s,Groups=%s,AssociatePublicIpAddress=%s" % (subnet, s["groups"][key],
                                                                                 "true" if public else "false"),
            "--iam-instance-profile", "Name=%s" % name,
            "--metadata-options", "HttpTokens=required,HttpEndpoint=enabled",
            "--block-device-mappings",
            j([{"DeviceName": "/dev/xvda", "Ebs": {"VolumeSize": 8, "VolumeType": "gp3", "Encrypted": True}}]),
            "--tag-specifications", tags("instance", name),
            # One token for every attempt: a start that succeeded behind a failed
            # answer returns that machine instead of starting a second.
            "--client-token", "%s-%s" % (name, s["run"]), *extra,
            bills=bills, retry=NOT_READY_YET)["Instances"][0]["InstanceId"]
        if extra and c.apply:
            os.unlink(extra[1][7:])
    c.wait("until the %s is running" % what, "ec2", "wait", "instance-running", "--instance-ids", instance)
    return instance


def way_out(c, s):
    """What the private subnets' way out points at now: an id, or None."""
    for route in s["private_routes"]:
        if route.get("DestinationCidrBlock") == "0.0.0.0/0":
            return route.get("NatGatewayId") or route.get("InstanceId") or route.get("GatewayId") or "something else"
    return None


def fixed_address(c, n, name):
    found = c.look("ec2", "describe-addresses", "--filters", "Name=tag:Name,Values=%s" % name)
    have = (found or {}).get("Addresses", [])
    if have:
        return have[0]["AllocationId"], have[0].get("InstanceId") or have[0].get("NetworkInterfaceId")
    return c.change("create", "one fixed public address for outgoing calls", "ec2", "allocate-address",
                    "--domain", "vpc", "--tag-specifications", tags("elastic-ip", name),
                    bills="by the hour, in use or not")["AllocationId"], None


def exit_door(c, cfg, s, n):
    """The one way private parts call out to the internet. It is the usual
    surprise on a first bill, so it is made only when the configuration asks."""
    kind, name = cfg["network"]["exit"], n.of("exit")
    if kind == "none":
        return
    points_at = way_out(c, s)
    if kind == "gateway":
        found = c.look("ec2", "describe-nat-gateways", "--filter", "Name=vpc-id,Values=%s" % s["vpc"],
                       "Name=tag:Name,Values=%s" % name, "Name=state,Values=pending,available")
        have = (found or {}).get("NatGateways", [])
        if have:
            target = have[0]["NatGatewayId"]
        else:
            address, _holder = fixed_address(c, n, name)
            target = c.change("create", "the exit: a gateway the cloud runs", "ec2", "create-nat-gateway",
                              "--subnet-id", s["public_subnets"][0], "--allocation-id", address,
                              "--tag-specifications", tags("natgateway", name),
                              bills="by the hour whatever passes through it, and by what does"
                              )["NatGateway"]["NatGatewayId"]
        if not have or have[0]["State"] != "available":
            c.wait("until the exit is ready", "ec2", "wait", "nat-gateway-available", "--nat-gateway-ids", target)
        flag = "--nat-gateway-id"
    else:
        rules = "\n".join('iptables -t nat -A POSTROUTING -o "$IFACE" -s %s -j MASQUERADE' % cidr
                          for cidr in s["private_cidrs"])
        target = machine(c, s, n, "exit", "exit machine", cfg["network"]["exit_size"], s["public_subnets"][0], True,
                         "by the hour", first_boot=EXIT_FIRST_BOOT % {"rules": rules})
        # A machine that forwards traffic not addressed to it must have this check off.
        c.change("ensure", "the exit machine may forward traffic that is not its own", "ec2",
                 "modify-instance-attribute", "--instance-id", target, "--no-source-dest-check")
        address, holder = fixed_address(c, n, name)
        if holder is None:
            c.change("create", "the fixed address is the exit machine's", "ec2", "associate-address",
                     "--allocation-id", address, "--instance-id", target)
        elif holder != target:
            raise Refused("the fixed outgoing address is held by %s, not by the exit machine" % holder)
        if points_at != target and c.apply and not forwards(c, target):
            # Only take the route once it forwards: never trust that the first start finished.
            raise Refused("the exit machine %s never reported that it forwards traffic. The route was left as it was"
                          % target)
        flag = "--instance-id"
    if points_at is None:
        c.change("create", "private subnets call out through the exit", "ec2", "create-route", "--route-table-id",
                 s["private_table"], "--destination-cidr-block", "0.0.0.0/0", flag, target)
    elif points_at != target:
        c.note("The private subnets' way out points at %s, not at the exit this configuration describes. "
               "The pack does not re-point it." % points_at)


def forwards(c, instance):
    """Ask the machine itself, through the session service, whether it forwards
    traffic and will still do so after a restart."""
    for _ in range(40):
        info = c.look("ssm", "describe-instance-information", "--filters", "Key=InstanceIds,Values=%s" % instance)
        online = [i for i in info.get("InstanceInformationList", []) if i.get("PingStatus") == "Online"]
        if online:
            sent = c.ask("ssm", "send-command", "--instance-ids", instance, "--document-name", "AWS-RunShellScript",
                         "--parameters", j({"commands": [FORWARDS], "executionTimeout": ["60"]}))
            for _ in range(20):
                c.sleep()
                got = c.look("ssm", "get-command-invocation", "--command-id", sent["Command"]["CommandId"],
                             "--instance-id", instance, missing=("InvocationDoesNotExist",))
                if got and got.get("Status") in ("Success", "Failed", "Cancelled", "TimedOut"):
                    if got.get("StandardOutputContent", "").strip() == "ready":
                        return True
                    break
        c.sleep()
    return False


def operator_door(c, cfg, s, n):
    db = cfg.get("database")
    if db and db["operator_door"]:
        s["door"] = machine(c, s, n, "door", "operator's door to the database", db["door_size"],
                            s["private_subnets"][0], False, "by the hour")


# --- the load balancer and the domain's names ---

def load_balancer(c, cfg, s, n):
    name = n.of("lb")
    found = c.look("elbv2", "describe-load-balancers", "--names", name, missing=("LoadBalancerNotFound",))
    lb = found["LoadBalancers"][0] if found else c.change(
        "create", "load balancer %s, in two zones" % name, "elbv2", "create-load-balancer", "--name", name,
        "--type", "application", "--scheme", "internet-facing", "--ip-address-type", "ipv4",
        "--security-groups", s["groups"]["lb"], "--subnets", *s["public_subnets"],
        bills="by the hour, plus one public address for each zone")["LoadBalancers"][0]
    s["lb"] = lb
    arn = lb["LoadBalancerArn"]
    c.change("ensure", "an idle connection is closed after %d seconds" % cfg["load_balancer"]["idle_seconds"],
             "elbv2", "modify-load-balancer-attributes", "--load-balancer-arn", arn,
             "--attributes", "Key=idle_timeout.timeout_seconds,Value=%d" % cfg["load_balancer"]["idle_seconds"])
    s["targets"] = {}
    for svc in cfg["services"]:
        target = n.of(svc["name"])
        found = c.look("elbv2", "describe-target-groups", "--names", target, missing=("TargetGroupNotFound",))
        s["targets"][svc["name"]] = found["TargetGroups"][0]["TargetGroupArn"] if found else c.change(
            "create", "where the load balancer sends %s, with a health check on %s" % (svc["host"], svc["health_path"]),
            "elbv2", "create-target-group", "--name", target, "--protocol", "HTTP", "--port", svc["port"],
            "--vpc-id", s["vpc"], "--target-type", "ip", "--health-check-protocol", "HTTP",
            "--health-check-path", svc["health_path"], "--health-check-interval-seconds", 30,
            "--healthy-threshold-count", 2, "--unhealthy-threshold-count", 5,
            "--matcher", "HttpCode=200")["TargetGroups"][0]["TargetGroupArn"]
        sticky = ["Key=stickiness.enabled,Value=true", "Key=stickiness.type,Value=lb_cookie"] if svc.get("sticky") \
            else ["Key=stickiness.enabled,Value=false"]
        c.change("ensure", "%s: a copy being replaced gets two minutes to finish what it is doing" % target,
                 "elbv2", "modify-target-group-attributes", "--target-group-arn", s["targets"][svc["name"]],
                 "--attributes", "Key=deregistration_delay.timeout_seconds,Value=120", *sticky)
    if not s.get("certificate_issued"):
        c.wait("until the certificate is issued (minutes to hours; it waits on the domain's records)",
               "acm", "wait", "certificate-validated", "--certificate-arn", s["certificate"], rounds=12)
    found = c.look("elbv2", "describe-listeners", "--load-balancer-arn", arn)
    listeners = {l["Port"]: l["ListenerArn"] for l in (found or {}).get("Listeners", [])}
    nothing = j([{"Type": "fixed-response", "FixedResponseConfig": {"StatusCode": "404", "ContentType": "text/plain",
                                                                   "MessageBody": "Not found"}}])
    secure = listeners.get(443) or c.change(
        "create", "the encrypted door (443); a name it does not know gets a plain not-found",
        "elbv2", "create-listener", "--load-balancer-arn", arn, "--protocol", "HTTPS", "--port", 443,
        "--ssl-policy", "ELBSecurityPolicy-TLS13-1-2-2021-06", "--certificates", "CertificateArn=%s" % s["certificate"],
        "--default-actions", nothing)["Listeners"][0]["ListenerArn"]
    if 80 not in listeners:
        c.change("create", "the unencrypted door (80) only forwards to the encrypted one", "elbv2", "create-listener",
                 "--load-balancer-arn", arn, "--protocol", "HTTP", "--port", 80, "--default-actions",
                 j([{"Type": "redirect", "RedirectConfig": {"Protocol": "HTTPS", "Port": "443",
                                                           "StatusCode": "HTTP_301"}}]))
    found = c.look("elbv2", "describe-rules", "--listener-arn", secure)
    rules = (found or {}).get("Rules", [])
    served = {v for r in rules for cond in r.get("Conditions", []) if cond.get("Field") == "host-header"
              for v in cond.get("Values", []) + cond.get("HostHeaderConfig", {}).get("Values", [])}
    used = [int(r["Priority"]) for r in rules if str(r.get("Priority", "")).isdigit()]
    for svc in cfg["services"]:
        if svc["host"] in served:
            continue
        used.append(max(used or [0]) + 10)
        c.change("create", "%s goes to the %s service" % (svc["host"], svc["name"]), "elbv2", "create-rule",
                 "--listener-arn", secure, "--priority", used[-1],
                 "--conditions", j([{"Field": "host-header", "Values": [svc["host"]]}]),
                 "--actions", j([{"Type": "forward", "TargetGroupArn": s["targets"][svc["name"]]}]))
    for svc in cfg["services"]:
        point_name(c, s, svc["host"], lb)


def point_name(c, s, host, lb):
    """Point one name at the load balancer. A name that already points
    somewhere else is shown as a change: it moves real traffic."""
    if foundation.record_at(c, s, host, "CNAME"):
        raise Refused("%s already has a record of another kind. Remove or move it by hand first" % host)
    have = foundation.record_at(c, s, host, "A")
    at = ((have or {}).get("AliasTarget") or {}).get("DNSName", "").rstrip(".").lower()
    if at and not pending(lb["DNSName"]) and at.endswith(lb["DNSName"].lower()):
        return
    was = " (it pointed at %s)" % (at or "an address") if have else ""
    foundation.records(c, s, "change" if have else "create", "%s points at the load balancer%s" % (host, was), [{
        "Action": "UPSERT", "ResourceRecordSet": {"Name": host, "Type": "A", "AliasTarget": {
            "HostedZoneId": lb["CanonicalHostedZoneId"], "DNSName": lb["DNSName"], "EvaluateTargetHealth": False}}}])


# --- containers ---

def capacity(cfg):
    if cfg["containers"]["spare_capacity"]:
        # One copy always on ordinary capacity; the rest on capacity the cloud may
        # take back. With equal weights every copy went to ordinary capacity.
        return ["capacityProvider=FARGATE,base=1,weight=0", "capacityProvider=FARGATE_SPOT,weight=1"]
    return ["capacityProvider=FARGATE,weight=1"]


def cluster(c, cfg, s, n):
    name = n.base
    found = c.look("ecs", "describe-clusters", "--clusters", name)
    if not [x for x in (found or {}).get("clusters", []) if x.get("status") == "ACTIVE"]:
        providers = ["FARGATE", "FARGATE_SPOT"] if cfg["containers"]["spare_capacity"] else ["FARGATE"]
        c.change("create", "container cluster %s" % name, "ecs", "create-cluster", "--cluster-name", name,
                 "--capacity-providers", *providers, "--default-capacity-provider-strategy", *capacity(cfg))


def services(c, cfg, s, n, image=None):
    """Start each service that does not run yet. A service that runs is left
    alone: from then on a new version is the release's business, not setup's."""
    made = []
    for svc in cfg["services"]:
        name = n.of(svc["name"])
        found = c.look("ecs", "describe-services", "--cluster", n.base, "--services", name,
                       missing=("ClusterNotFoundException",))
        if [x for x in (found or {}).get("services", []) if x.get("status") == "ACTIVE"]:
            continue
        # A copy cannot start while a setting it is handed is missing, so this
        # is checked before the service is made, not found out from a failed start.
        absent = foundation.missing_settings(c, cfg, n, svc.get("settings", []))
        if not c.apply:
            # In a plan, the settings the pack fills in itself are not there yet, and will be.
            absent = [x for x in absent or [] if x in cfg["settings"]["required"]]
        if absent:
            c.wait_for("service %s: these settings must be in the store first: %s" % (svc["name"], ", ".join(absent)))
            continue
        if not image and not c.offline:
            c.wait_for("service %s: push its first image, then run this again with --image and its tag" % svc["name"])
            continue
        tag = image or Pending("<tag>")
        if c.look("ecr", "describe-images", "--repository-name", n.repository(svc["name"]), "--image-ids",
                  "imageTag=%s" % tag, missing=("ImageNotFoundException", "RepositoryNotFoundException")) is None \
                and not c.offline:
            c.wait_for("service %s: no image tagged %s is in its registry yet" % (svc["name"], tag))
            continue
        container = {
            "name": svc["name"], "image": "%s:%s" % (s["images"][svc["name"]], tag), "essential": True,
            "portMappings": [{"containerPort": svc["port"], "protocol": "tcp"}],
            "environment": [{"name": k, "value": v} for k, v in sorted(svc.get("environment", {}).items())],
            # Names only: the cluster fetches each value as the container starts.
            "secrets": [{"name": x, "valueFrom": n.arn("ssm", "parameter" + n.setting(x))}
                        for x in svc.get("settings", [])],
            "logConfiguration": {"logDriver": "awslogs", "options": {
                "awslogs-group": n.log_group(svc["name"]), "awslogs-region": cfg["region"],
                "awslogs-stream-prefix": svc["name"]}}}
        definition = c.change(
            "create", "how one copy of %s runs (%s cpu units, %s MB)" % (svc["name"], svc["cpu"], svc["memory"]),
            "ecs", "register-task-definition", "--family", name, "--network-mode", "awsvpc",
            "--requires-compatibilities", "FARGATE", "--cpu", svc["cpu"], "--memory", svc["memory"],
            "--runtime-platform", "cpuArchitecture=%s,operatingSystemFamily=LINUX" % cfg["containers"]["architecture"],
            "--execution-role-arn", s["roles"]["start"], "--task-role-arn", s["roles"][svc["name"]],
            "--container-definitions", j([container]))["taskDefinition"]["taskDefinitionArn"]
        c.change(
            "create", "service %s: %d copies, at most %d%% of that during a release, undone by itself if a release fails"
            % (svc["name"], svc["copies"], svc["max_percent_during_release"]),
            "ecs", "create-service", "--cluster", n.base, "--service-name", name, "--task-definition", definition,
            "--desired-count", svc["copies"], "--capacity-provider-strategy", *capacity(cfg),
            "--network-configuration", "awsvpcConfiguration={subnets=[%s],securityGroups=[%s],assignPublicIp=ENABLED}"
            % (",".join(s["public_subnets"]), s["groups"]["app"]),
            "--load-balancers", "targetGroupArn=%s,containerName=%s,containerPort=%d"
            % (s["targets"][svc["name"]], svc["name"], svc["port"]),
            "--health-check-grace-period-seconds", 60,
            "--deployment-configuration", j({
                "minimumHealthyPercent": 100, "maximumPercent": svc["max_percent_during_release"],
                "deploymentCircuitBreaker": {"enable": True, "rollback": True}}),
            bills="by the second for every copy that runs, and a public address for each", retry=NOT_READY_YET)
        made.append(name)
    if made:
        c.wait("until every new service is steady", "ecs", "wait", "services-stable", "--cluster", n.base,
               "--services", *made)


# --- functions ---

def placeholder():
    """A package to make a function with. Its real code arrives with a release."""
    path = os.path.join(tempfile.mkdtemp(prefix="placeholder-"), "placeholder.zip")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("README.txt", "Made by setup. The real code arrives with the first release.\n")
    return path


def allowed_by(c, function, sid):
    """The statement of that name in a function's own policy: what it names as
    the caller it lets in. None when there is no such statement."""
    found = c.look("lambda", "get-policy", "--function-name", function, missing=("ResourceNotFoundException",))
    if not found:
        return None
    for st in json.loads(found["Policy"]).get("Statement", []):
        if st.get("Sid") == sid:
            # The cloud's own pages write this key in two cases; take either.
            named = {k.lower(): v for k, v in ((st.get("Condition") or {}).get("ArnLike") or {}).items()}
            return named.get("aws:sourcearn", "")
    return None


def functions(c, cfg, s, n):
    inside = "SubnetIds=%s,SecurityGroupIds=%s" % (",".join(s["private_subnets"]), s["groups"].get("functions", ""))
    package = None
    for fn in cfg.get("functions", []):
        name = n.of(fn["name"])
        found = c.look("lambda", "get-function-configuration", "--function-name", name,
                       missing=("ResourceNotFoundException",))
        if found is not None:
            placed = bool((found.get("VpcConfig") or {}).get("SubnetIds"))
            if placed != fn["reaches_database"]:
                c.note("Function %s runs %s the private network; the configuration says the opposite. "
                       "The pack does not move a function that exists." % (name, "inside" if placed else "outside"))
        else:
            package = package or (placeholder() if c.apply else "<an empty package>")
            where = ["--vpc-config", inside] if fn["reaches_database"] else []
            c.change("create", "function %s%s" % (name, ", inside the private network" if where else ""),
                     "lambda", "create-function", "--function-name", name, "--runtime", fn["runtime"],
                     "--handler", fn["handler"], "--role", s["roles"][fn["name"]], "--zip-file", "fileb://" + package,
                     "--timeout", fn["timeout_seconds"], "--memory-size", fn["memory_mb"],
                     "--environment", "Variables={ENVIRONMENT=%s}" % cfg["environment"], *where,
                     retry=NOT_READY_YET)
        if fn.get("at_once"):
            # A cap, so its runs can never take every database connection.
            c.change("ensure", "%s: at most %d runs at once" % (name, fn["at_once"]), "lambda",
                     "put-function-concurrency", "--function-name", name,
                     "--reserved-concurrent-executions", fn["at_once"])
        if fn.get("schedule"):
            rule = n.of(fn["name"] + "-schedule")
            arn = n.arn("events", "rule/" + rule)
            # Put on every run, so this file stays the one place the schedule is set.
            c.change("ensure", "%s runs on the schedule %s" % (name, fn["schedule"]), "events", "put-rule",
                     "--name", rule, "--schedule-expression", fn["schedule"], "--state", "ENABLED")
            if allowed_by(c, name, "schedule") is None:
                c.change("create", "the schedule may start %s" % name, "lambda", "add-permission",
                         "--function-name", name, "--statement-id", "schedule", "--action", "lambda:InvokeFunction",
                         "--principal", "events.amazonaws.com", "--source-arn", arn)
            put = c.change("ensure", "the schedule's target is %s" % name, "events", "put-targets", "--rule", rule,
                           "--targets", "Id=1,Arn=%s" % n.arn("lambda", "function:" + name))
            if not pending(put) and put.get("FailedEntryCount"):
                # This call can fail in part and still say it succeeded.
                raise Refused("the schedule of %s did not take its target: %s" % (name, j(put.get("FailedEntries"))))


# --- incoming mail ---

def mail_rule(c, cfg, s, n):
    """Hand each message for the sub-domain to the store, then to the function.
    The account has one active set of rules for all its incoming mail: add to
    it, and never switch to another, which would silently turn the rest off."""
    mail = cfg["email_in"]
    function, rule = n.of(mail["function"]), n.of("mail-in")
    active = c.look("ses", "describe-active-receipt-rule-set")
    active = ((active or {}).get("Metadata") or {}).get("Name")
    if not active:
        own = n.project + "-mail"
        if c.look("ses", "describe-receipt-rule-set", "--rule-set-name", own, missing=("RuleSetDoesNotExist",)) is None:
            c.change("create", "a set of rules for incoming mail (the account has none)", "ses",
                     "create-receipt-rule-set", "--rule-set-name", own)
        # Looked at again just before: never switch away from a set that became active meanwhile.
        again = c.look("ses", "describe-active-receipt-rule-set")
        active = ((again or {}).get("Metadata") or {}).get("Name")
        if not active:
            c.change("change", "that set becomes the account's active one (none was)", "ses",
                     "set-active-receipt-rule-set", "--rule-set-name", own)
            active = own
    rule_arn = n.arn("ses", "receipt-rule-set/%s:receipt-rule/%s" % (active, rule))
    # Before the rule: the mail service checks this when the rule is made.
    names = allowed_by(c, function, "incoming-mail")
    if names is not None and names != rule_arn:
        c.change("change", "the permission for incoming mail named another set of rules; it is taken off first",
                 "lambda", "remove-permission", "--function-name", function, "--statement-id", "incoming-mail")
    if names != rule_arn:
        c.change("create", "the mail service may start %s, for this rule in this account only" % function,
                 "lambda", "add-permission", "--function-name", function, "--statement-id", "incoming-mail",
                 "--action", "lambda:InvokeFunction", "--principal", "ses.amazonaws.com",
                 "--source-account", s["account"], "--source-arn", rule_arn)
    if c.look("ses", "describe-receipt-rule", "--rule-set-name", active, "--rule-name", rule,
              missing=("RuleDoesNotExist", "RuleSetDoesNotExist")) is None:
        c.change("create", "incoming mail for %s: scanned, kept %d days, handed to %s"
                 % (mail["domain"], mail["keep_days"], function), "ses", "create-receipt-rule",
                 "--rule-set-name", active, "--rule", j({
                     "Name": rule, "Enabled": True, "TlsPolicy": "Require", "ScanEnabled": True,
                     "Recipients": [mail["domain"]],
                     "Actions": [{"S3Action": {"BucketName": s["mail_store"],
                                               "ObjectKeyPrefix": foundation.MAIL_PREFIX}},
                                 {"LambdaAction": {"FunctionArn": n.arn("lambda", "function:" + function),
                                                   "InvocationType": "Event"}}]}))
    s["mail_ready"] = s.get("mail_verified")
    if not s["mail_ready"]:
        c.wait_for("incoming mail: the mail service has not confirmed %s yet. Its records take minutes, sometimes "
                   "days, to be seen. Run this again later" % mail["domain"])
