"""The go-live pack's cloud setup (packs/go-live/cloud/).

Nothing here touches a real account. The cloud's command-line client is a
stand-in on PATH that logs every call and answers from a list of rules, the way
testkit.py stands in for the AI tool and the code host. Two accounts are played:
an empty one, and one where everything the pack makes is already there.

  python3 -m unittest discover -s packs/go-live/cloud -p 'test_*.py'
"""

import glob
import json
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "engine"))
import testkit as k  # noqa: E402
import testkit_prose as prose  # noqa: E402

PACK = os.path.join(k.ROOT, "packs", "go-live", "cloud")
sys.path.insert(0, PACK)
import client  # noqa: E402
import compute  # noqa: E402
import config  # noqa: E402

ACCOUNT = "111122223333"
EXAMPLE = os.path.join(PACK, "config.example.json")
PROSE = [os.path.join(k.ROOT, "packs", "go-live", "README.md"), os.path.join(PACK, "README.md"),
         os.path.join(PACK, "rules.md")]

# The stand-in. A rule is {"call": "service operation", "has": text the call
# must hold, "after": a call that must have been made earlier, and "say": the
# answer or "error": the code}. The first rule that fits answers; a call no
# rule fits answers {}. "#N" in an answer is how many times that call was made.
# What a role was last given is remembered, as the real thing remembers it.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
d = os.environ["STUB_DIR"]
args = sys.argv[1:]
log = os.path.join(d, "aws.log")
before = [json.loads(l) for l in open(log)] if os.path.exists(log) else []
with open(log, "a") as f:
    f.write(json.dumps(args) + "\n")
with open(os.path.join(d, "env.log"), "a") as f:
    f.write(json.dumps({key: os.environ.get(key) for key in ("AWS_PAGER", "AWS_CLI_ERROR_FORMAT")}) + "\n")
name = lambda a: " ".join(a[:3] if a[1] == "wait" else a[:2])
call, joined = name(args), " ".join(args)

def fail(code, message="the stand-in was told to"):
    sys.stderr.write("\naws: [ERROR]: An error occurred (%s) when calling the %s operation: %s\n"
                     "Additional error details:\n" % (code, "".join(w.title() for w in args[1].split("-")), message))
    sys.exit(254)

broken = os.environ.get("FAKE_FAIL")
if broken and call == broken:
    fail("Boom")
if args[1] == "wait" and os.environ.get("FAKE_WAIT_RUNS_OUT") == call:
    sys.stderr.write("\nWaiter %s failed: Max attempts exceeded\n" % args[2]); sys.exit(255)
opt = lambda a, o: a[a.index(o) + 1] if o in a else None
if call == "iam get-role-policy":
    for b in reversed(before):
        if b[:2] == ["iam", "put-role-policy"] and opt(b, "--role-name") == opt(args, "--role-name") \
                and opt(b, "--policy-name") == opt(args, "--policy-name"):
            print(json.dumps({"PolicyDocument": json.loads(opt(b, "--policy-document"))})); sys.exit(0)
earlier = [name(b) for b in before]
for rule in json.load(open(os.path.join(d, "world.json"))):
    if rule["call"] != call or rule.get("has", "") not in joined + " ":
        continue
    if "after" in rule and rule["after"] not in earlier:
        continue
    if "error" in rule:
        fail(rule["error"], "no such thing")
    print(json.dumps(rule.get("say", {})).replace("#N", str(earlier.count(call) + 1))); sys.exit(0)
print("{}")
'''

MISSING = {
    "rds describe-db-subnet-groups": "DBSubnetGroupNotFoundFault", "rds describe-db-instances": "DBInstanceNotFound",
    "elasticache describe-cache-subnet-groups": "CacheSubnetGroupNotFoundFault",
    "elasticache describe-cache-clusters": "CacheClusterNotFound", "s3api head-bucket": "404",
    "iam get-role": "NoSuchEntity", "iam get-role-policy": "NoSuchEntity", "iam get-instance-profile": "NoSuchEntity",
    "iam get-open-id-connect-provider": "NoSuchEntity", "ecr describe-repositories": "RepositoryNotFoundException",
    "ecr describe-images": "ImageNotFoundException", "elbv2 describe-load-balancers": "LoadBalancerNotFound",
    "elbv2 describe-target-groups": "TargetGroupNotFound",
    "lambda get-function-configuration": "ResourceNotFoundException", "lambda get-policy": "ResourceNotFoundException",
    "ssm get-parameter": "ParameterNotFound", "ses describe-receipt-rule-set": "RuleSetDoesNotExist",
    "ses describe-receipt-rule": "RuleDoesNotExist", "events describe-rule": "ResourceNotFoundException",
    "ecs describe-services": "ClusterNotFoundException",
}
LB = {"LoadBalancerArn": "lb-arn", "DNSName": "lb-1.elb.example", "CanonicalHostedZoneId": "ZLB"}
DB = {"DBInstanceStatus": "available", "Endpoint": {"Address": "db.internal.example", "Port": 5432},
      "MasterUserSecret": {"SecretArn": "secret-arn"}, "PubliclyAccessible": False, "StorageEncrypted": True,
      "DeletionProtection": True, "BackupRetentionPeriod": 14, "MultiAZ": False}
CACHE = {"CacheClusterStatus": "available", "CacheNodes": [{"Endpoint": {"Address": "cache.internal.example", "Port": 6379}}]}
PROOF = {"Certificate": {"Status": "PENDING_VALIDATION", "DomainValidationOptions": [
    {"ResourceRecord": {"Name": "_proof.paperboat.example.", "Type": "CNAME", "Value": "_value.acm.example."}}]}}


def example():
    with open(EXAMPLE) as fh:
        return json.load(fh)


def say(call, answer, **more):
    return dict({"call": call, "say": answer}, **more)


def always(cfg):
    """What is true of any account the pack may be pointed at."""
    stores = ["SESSION_KEY", "EMAIL_SERVICE_KEY"] + sorted(cfg["settings"]["write"])
    n = config.Names(cfg, ACCOUNT)
    return [
        say("sts get-caller-identity", {"Account": ACCOUNT}),
        say("ec2 describe-vpcs", {"Vpcs": [{"VpcId": "vpc-1"}]}),
        say("ec2 describe-subnets", {"Subnets": [{"SubnetId": "subnet-pub-a"}, {"SubnetId": "subnet-pub-b"}]},
            has="default-for-az"),
        say("route53 list-hosted-zones-by-name", {"HostedZones": [
            {"Id": "/hostedzone/ZPRIVATE", "Name": "paperboat.example.", "Config": {"PrivateZone": True}},
            {"Id": "/hostedzone/ZONE1", "Name": "paperboat.example.", "Config": {"PrivateZone": False}}]}),
        say("ssm get-parameter", {"Parameter": {"Value": "ami-1"}}, has=compute.MACHINE_IMAGE),
        say("ssm describe-parameters", {"Parameters": [{"Name": n.setting(x)} for x in stores]}),
        say("ssm describe-instance-information", {"InstanceInformationList": [{"PingStatus": "Online"}]}),
        say("ssm send-command", {"Command": {"CommandId": "c-1"}}),
        say("ssm get-command-invocation", {"Status": "Success", "StandardOutputContent": "ready\n"}),
        say("ecr describe-images", {"imageDetails": [{}]}, has="imageTag=v1 "),
        say("sesv2 get-email-identity", {"DkimAttributes": {"SigningHostedZone": "dkim.zone.example"}}),
    ]


def empty(cfg):
    """An account with nothing of the project's in it, and what each call that
    makes a thing hands back."""
    made = [
        say("acm request-certificate", {"CertificateArn": "cert-arn"}), say("acm describe-certificate", PROOF),
        say("ses verify-domain-identity", {"VerificationToken": "token-1"}),
        say("ses verify-domain-dkim", {"DkimTokens": ["k1", "k2", "k3"]}),
        say("ses get-identity-verification-attributes", {"VerificationAttributes": {}}),
        say("ec2 create-route-table", {"RouteTable": {"RouteTableId": "rtb-1"}}),
        say("ec2 create-subnet", {"Subnet": {"SubnetId": "subnet-priv-#N"}}),
        say("ec2 create-security-group", {"GroupId": "sg-#N"}),
        say("ec2 run-instances", {"Instances": [{"InstanceId": "i-#N"}]}),
        say("ec2 allocate-address", {"AllocationId": "eipalloc-1"}),
        say("ec2 create-nat-gateway", {"NatGateway": {"NatGatewayId": "nat-1"}}),
        say("rds create-db-instance", {"DBInstance": {"DBInstanceStatus": "creating"}}),
        say("rds describe-db-instances", {"DBInstances": [DB]}, after="rds create-db-instance"),
        say("elasticache describe-cache-clusters", {"CacheClusters": [CACHE]}, after="elasticache create-cache-cluster"),
        say("ecr create-repository", {"repository": {"repositoryUri": "registry.example/repo-#N"}}),
        say("elbv2 create-load-balancer", {"LoadBalancers": [LB]}),
        say("elbv2 create-target-group", {"TargetGroups": [{"TargetGroupArn": "tg-#N"}]}),
        say("elbv2 create-listener", {"Listeners": [{"ListenerArn": "listener-#N"}]}),
        say("ecs register-task-definition", {"taskDefinition": {"taskDefinitionArn": "taskdef-#N"}}),
        say("iam list-attached-role-policies", {"AttachedPolicies": []}),
        say("route53 list-resource-record-sets", []),
    ]
    return always(cfg) + made + [{"call": call, "error": code} for call, code in MISSING.items()]


def full(cfg):
    """An account where everything the pack makes is already there, as the
    configuration says it should be."""
    n = config.Names(cfg, ACCOUNT)
    ids = {key: "sg-" + key for key in ("lb", "app", "functions", "door", "exit", "database", "cache")}
    inside = [{"IpProtocol": "-1", "UserIdGroupPairs": [{"GroupId": g} for g in ids.values()],
               "IpRanges": [{"CidrIp": s["cidr"]} for s in cfg["network"]["private_subnets"]]}]
    world = always(cfg)
    for key, gid in ids.items():
        rules = [{"IpProtocol": "tcp", "FromPort": p, "ToPort": p, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}
                 for p in (80, 443)] if key == "lb" else inside
        world.append(say("ec2 describe-security-groups", {"SecurityGroups": [{"GroupId": gid, "IpPermissions": rules}]},
                         has="Values=%s " % n.of(key)))
    for spec in cfg["network"]["private_subnets"]:
        world.append(say("ec2 describe-subnets", {"Subnets": [{"SubnetId": "subnet-" + spec["zone"],
                                                               "AvailabilityZone": spec["zone"]}]}, has=spec["cidr"]))
    values = {"database.host": DB["Endpoint"]["Address"], "database.port": "5432", "database.name": "paperboat",
              "database.user": "paperboat_admin", "database.password_secret": "secret-arn",
              "cache.host": "cache.internal.example", "cache.port": "6379", "storage.uploads": n.bucket("uploads"),
              "email_out.from": cfg["email_out"]["from"], "email_in.domain": cfg["email_in"]["domain"]}
    for name, source in cfg["settings"]["write"].items():
        world.append(say("ssm get-parameter", {"Parameter": {"Value": values[source]}}, has=n.setting(name) + " "))
    rule_arn = n.arn("ses", "receipt-rule-set/main:receipt-rule/" + n.of("mail-in"))
    policy = {"Statement": [{"Sid": "schedule", "Condition": {"ArnLike": {"AWS:SourceArn": "x"}}},
                            {"Sid": "incoming-mail", "Condition": {"ArnLike": {"aws:SourceArn": rule_arn}}}]}
    for group in [n.log_group(x["name"]) for x in cfg["services"]] + \
                 [n.function_log_group(x["name"]) for x in cfg["functions"]]:
        world.append(say("logs describe-log-groups", {"logGroups": [{"logGroupName": group, "retentionInDays": 7}]},
                         has=group + " "))
    alias = {"Name": "x.", "Type": "A", "AliasTarget": {"DNSName": "dualstack.lb-1.elb.example.", "HostedZoneId": "ZLB",
                                                        "EvaluateTargetHealth": False}}
    world += [
        say("acm list-certificates", {"CertificateSummaryList": [
            {"DomainName": "*.paperboat.example", "CertificateArn": "cert-arn"}]}),
        say("acm describe-certificate", {"Certificate": {"Status": "ISSUED"}}),
        say("ses get-identity-verification-attributes", {"VerificationAttributes": {
            cfg["email_in"]["domain"]: {"VerificationStatus": "Success"}}}),
        say("ec2 describe-route-tables", {"RouteTables": [{"RouteTableId": "rtb-1", "Routes": [
            {"DestinationCidrBlock": "0.0.0.0/0", "InstanceId": "i-exit"}]}]}),
        say("ec2 describe-vpc-endpoints", {"VpcEndpoints": [{"VpcEndpointId": "vpce-1", "RouteTableIds": ["rtb-1"]}]}),
        say("rds describe-db-instances", {"DBInstances": [DB]}),
        say("elasticache describe-cache-clusters", {"CacheClusters": [CACHE]}),
        say("iam list-attached-role-policies", {"AttachedPolicies": [
            {"PolicyArn": compute.MANAGED + p, "PolicyName": p.split("/")[-1]} for p in (
                "service-role/AmazonECSTaskExecutionRolePolicy", "service-role/AWSLambdaBasicExecutionRole",
                "service-role/AWSLambdaVPCAccessExecutionRole", "AmazonSSMManagedInstanceCore")]}),
        say("iam list-role-policies", {"PolicyNames": ["its-rights"]}),
        say("iam get-instance-profile", {"InstanceProfile": {"Roles": [{"RoleName": "a-role"}]}}),
        say("iam get-role-policy", None, error="NoSuchEntity"),
        say("ecr describe-repositories", {"repositories": [{"repositoryUri": "registry.example/repo"}]}),
        say("ec2 describe-instances", {"Reservations": [{"Instances": [
            {"InstanceId": "i-exit", "State": {"Name": "running"}}]}]}, has=n.of("exit") + " "),
        say("ec2 describe-instances", {"Reservations": [{"Instances": [
            {"InstanceId": "i-door", "State": {"Name": "running"}}]}]}, has=n.of("door") + " "),
        say("ec2 describe-addresses", {"Addresses": [{"AllocationId": "eipalloc-1", "InstanceId": "i-exit"}]}),
        say("elbv2 describe-load-balancers", {"LoadBalancers": [LB]}),
        say("elbv2 describe-target-groups", {"TargetGroups": [{"TargetGroupArn": "tg-1"}]}),
        say("elbv2 describe-listeners", {"Listeners": [{"Port": 443, "ListenerArn": "listener-443"},
                                                      {"Port": 80, "ListenerArn": "listener-80"}]}),
        say("elbv2 describe-rules", {"Rules": [{"Priority": "default", "Conditions": []}] + [
            {"Priority": str(10 * (i + 1)), "Conditions": [{"Field": "host-header", "Values": [x["host"]],
                                                           "HostHeaderConfig": {"Values": [x["host"]]}}]}
            for i, x in enumerate(cfg["services"])]}),
        say("route53 list-resource-record-sets", [alias], has="Type == 'A'"),
        say("route53 list-resource-record-sets", []),
        say("ecs describe-clusters", {"clusters": [{"status": "ACTIVE"}]}),
        say("ecs describe-services", {"services": [{"status": "ACTIVE"}]}),
        say("lambda get-function-configuration", {"VpcConfig": {"SubnetIds": ["subnet-1"]}}),
        say("lambda get-policy", {"Policy": json.dumps(policy)}),
        say("ses describe-active-receipt-rule-set", {"Metadata": {"Name": "main"}, "Rules": []}),
    ]
    return world


READS = ("describe-", "get-", "list-", "head-")
MAKES = ("create-", "run-", "allocate-", "request-", "register-", "authorize-", "associate-", "add-", "verify-",
         "set-", "start-", "delete-", "terminate-", "release-", "remove-", "detach-", "rm")


class Account:
    """A folder with the stand-in on PATH and a world for it to answer from."""

    def __init__(self, case, world=None, cfg=None):
        self.dir = k.tmp(case, "golive-")
        self.cfg = cfg or example()
        self.config = os.path.join(self.dir, "cloud.json")
        self.save()
        os.makedirs(os.path.join(self.dir, "bin"))
        k.write_stub(os.path.join(self.dir, "bin", "aws"), FAKE)
        self.world((world or empty)(self.cfg))

    def save(self):
        with open(self.config, "w") as fh:
            json.dump(self.cfg, fh)

    def world(self, rules):
        self.rules = rules
        with open(os.path.join(self.dir, "world.json"), "w") as fh:
            json.dump(rules, fh)

    def first(self, *rules):
        """Put rules ahead of the rest of the world."""
        self.world(list(rules) + self.rules)

    def run(self, tool, *args, **env):
        env = dict(k.base_env(), PATH="%s:%s" % (os.path.join(self.dir, "bin"), os.environ["PATH"]),
                   STUB_DIR=self.dir, ZUUBA_PACK_PAUSE_S="0", **env)
        return k.Result(subprocess.run([sys.executable, os.path.join(PACK, tool), "--config", self.config] + list(args),
                                       capture_output=True, text=True, env=env))

    def calls(self):
        path = os.path.join(self.dir, "aws.log")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            return [json.loads(line) for line in fh]

    def named(self):
        return [" ".join(c[:3] if c[1] == "wait" else c[:2]) for c in self.calls()]

    def forget(self):
        os.unlink(os.path.join(self.dir, "aws.log"))

    def changes(self):
        return [c for c in self.calls() if not c[1].startswith(READS) and c[1] != "wait"]

    def call(self, name, has=""):
        hits = [c for c in self.calls() if " ".join(c[:2]) == name and has in " ".join(c)]
        return hits[0] if hits else None


APPLY = ("--apply", "--account", ACCOUNT)
ONCE = {}


class Holder:
    """Stands in for a test case where a run is shared by several tests."""

    def __init__(self):
        self.cleanups = []

    def addCleanup(self, fn):
        self.cleanups.append(fn)


def once(name):
    """One run that several tests only read: (the account, the result)."""
    if name not in ONCE:
        holder = Holder()
        if name == "plan":
            a = Account(holder)
            ONCE[name] = (a, a.run("setup_cloud.py"), holder)
        elif name == "apply":
            a = Account(holder)
            ONCE[name] = (a, a.run("setup_cloud.py", "--image", "v1", "--commands", *APPLY), holder)
        elif name == "teardown":
            a = Account(holder, full)
            ONCE[name] = (a, a.run("teardown.py", *APPLY), holder)
    return ONCE[name][:2]


def tearDownModule():
    for _a, _r, holder in ONCE.values():
        for fn in holder.cleanups:
            fn()
    ONCE.clear()


class Plan(unittest.TestCase):
    def test_the_plan_is_the_default_and_calls_nothing_that_changes_anything(self):
        a, r = once("plan")
        self.assertEqual(r.status, 0, r)
        self.assertGreater(len(a.calls()), 20)
        for c in a.calls():
            self.assertTrue(c[1].startswith(READS), "a plan made a call that is not a read: %s" % " ".join(c[:2]))
        self.assertIn("This is a plan: nothing is changed.", r.stdout)
        self.assertIn("Nothing was changed.", r.stdout)
        self.assertIn("account %s" % ACCOUNT, r.stdout)

    def test_the_plan_says_each_thing_in_order_and_which_bill_while_idle(self):
        r = once("plan")[1]
        order = ["create   certificate for *.paperboat.example", "create   route table", "create   private subnet",
                 "create   database paperboat-production-db", "create   file store", "create   logs",
                 "create   role paperboat-production-start", "create   exit machine",
                 "create   load balancer", "create   container cluster", "create   function",
                 "wait     until the database is ready", "create   a set of rules for incoming mail",
                 "create   setting DB_NAME", "Bills while idle"]
        at = [r.stdout.find(text) for text in order]
        self.assertNotIn(-1, at, [o for o, i in zip(order, at) if i < 0])
        self.assertEqual(at, sorted(at), "the plan is out of order")
        idle = r.stdout[r.stdout.index("Bills while idle"):]
        for thing in ("database paperboat-production-db", "cache paperboat-production-cache", "load balancer",
                      "exit machine", "one fixed public address", "operator's door"):
            self.assertIn(thing, idle)
        # What costs nothing while idle is not on that list.
        for thing in ("route table", "firewall group", "function paperboat", "certificate"):
            self.assertNotIn(thing, idle)

    def test_the_plan_can_be_read_with_no_access_at_all(self):
        a = Account(self)
        r = a.run("setup_cloud.py", "--offline")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(a.calls(), [])
        self.assertIn("create   database paperboat-production-db", r.stdout)
        self.assertIn("create   service api", r.stdout)

    def test_commands_are_shown_word_for_word_on_request(self):
        r = Account(self).run("setup_cloud.py", "--commands")
        self.assertIn("aws rds create-db-instance --db-instance-identifier paperboat-production-db", r.stdout)

    def test_a_service_waits_for_its_first_image_and_its_settings_and_the_plan_says_so(self):
        self.assertIn("service api: push its first image", once("plan")[1].stdout)
        a = Account(self)
        a.first(say("ssm describe-parameters", {"Parameters": []}))
        r = a.run("setup_cloud.py", "--image", "v1")
        self.assertIn("service api: these settings must be in the store first: EMAIL_SERVICE_KEY, SESSION_KEY", r.stdout)
        self.assertIn("these settings, which only you can put in the store", r.stdout)
        self.assertNotIn("create   service api", r.stdout)
        # The web service is handed no setting, so nothing holds it back.
        self.assertIn("create   service web", r.stdout)


class Apply(unittest.TestCase):
    def test_changes_take_two_words_and_the_right_account(self):
        a = Account(self)
        r = a.run("setup_cloud.py", "--apply")
        self.assertEqual(r.status, 2, r)
        self.assertEqual(a.calls(), [])
        r = a.run("setup_cloud.py", "--apply", "--account", "999999999999")
        self.assertEqual(r.status, 3, r)
        self.assertIn("this access belongs to account %s" % ACCOUNT, r.stdout)
        self.assertEqual(a.named(), ["sts get-caller-identity"])

    def test_it_makes_everything_in_an_order_that_respects_waiting(self):
        a, r = once("apply")
        self.assertEqual(r.status, 0, r)
        made = a.named()
        order = ["acm request-certificate", "ses verify-domain-identity", "ec2 create-route-table",
                 "ec2 create-subnet", "rds create-db-instance", "elasticache create-cache-cluster",
                 "s3api create-bucket", "logs create-log-group", "iam create-role", "ec2 run-instances",
                 "elbv2 create-load-balancer", "acm wait certificate-validated", "elbv2 create-listener",
                 "ecs create-cluster", "lambda create-function", "rds wait db-instance-available",
                 "ses create-receipt-rule", "ssm put-parameter", "ecs create-service",
                 "ecs wait services-stable"]
        at = [made.index(x) if x in made else -1 for x in order]
        self.assertNotIn(-1, at, [o for o, i in zip(order, at) if i < 0])
        self.assertEqual(at, sorted(at), list(zip(order, at)))
        # The long waits come after the work that does not depend on them.
        self.assertLess(made.index("elbv2 create-load-balancer"), made.index("rds wait db-instance-available"))
        # The mail service checks the permission when the rule is made.
        permission = [i for i, c in enumerate(a.calls()) if c[:2] == ["lambda", "add-permission"]
                      and "ses.amazonaws.com" in c]
        self.assertLess(permission[0], made.index("ses create-receipt-rule"))
        self.assertIn("Done:", r.stdout)

    def test_the_database_is_private_encrypted_backed_up_and_protected_from_its_first_day(self):
        a = once("apply")[0]
        db = a.call("rds create-db-instance")
        for flag in ("--storage-encrypted", "--no-publicly-accessible", "--deletion-protection",
                     "--manage-master-user-password", "--copy-tags-to-snapshot"):
            self.assertIn(flag, db)
        self.assertEqual(db[db.index("--backup-retention-period") + 1], "14")
        self.assertEqual(db[db.index("--db-subnet-group-name") + 1], "paperboat-production-db")
        group = a.call("rds create-db-subnet-group")
        self.assertEqual(group[group.index("--subnet-ids") + 1:][:2], ["subnet-priv-1", "subnet-priv-2"])
        # Nothing reaches the database by address, only by naming a group.
        for c in a.calls():
            if c[:2] == ["ec2", "authorize-security-group-ingress"] and "5432" in " ".join(c):
                self.assertNotIn("CidrIp", " ".join(c))

    def test_no_secret_is_an_argument_and_none_is_ever_read(self):
        a, r = once("apply")
        for c in a.calls():
            self.assertNotIn("--master-user-password", c)
            self.assertNotIn("--with-decryption", c)
            self.assertNotIn("SecureString", c)
            self.assertNotEqual(c[:2], ["secretsmanager", "get-secret-value"])
        # Where the password is kept is written down; the password is not.
        kept = a.call("ssm put-parameter", "DB_PASSWORD_SECRET")
        self.assertEqual(kept[kept.index("--value") + 1], "secret-arn")
        self.assertNotIn("password=", r.stdout.lower())

    def test_a_store_of_files_is_private_and_its_settings_are_put_on_every_run(self):
        a = Account(self, full)
        a.run("setup_cloud.py", *APPLY)
        self.assertIsNone(a.call("s3api create-bucket"))
        for call in ("s3api put-public-access-block", "s3api put-bucket-encryption", "s3api put-bucket-policy",
                     "s3api put-bucket-lifecycle-configuration"):
            self.assertIsNotNone(a.call(call, "paperboat-uploads-%s-production" % ACCOUNT), call)
        block = a.call("s3api put-public-access-block")
        self.assertIn("BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true", block)
        mail = a.call("s3api put-bucket-policy", "mail-in")
        mail = json.loads(mail[mail.index("--policy") + 1])
        writer = [st for st in mail["Statement"] if st["Effect"] == "Allow"][0]
        self.assertEqual(writer["Principal"], {"Service": "ses.amazonaws.com"})
        self.assertEqual(writer["Condition"], {"StringEquals": {"aws:SourceAccount": ACCOUNT}})

    def test_run_again_it_makes_nothing_twice(self):
        a = Account(self, full)
        r = a.run("setup_cloud.py", "--image", "v1", *APPLY)   # the first run gives each role its rights
        self.assertEqual(r.status, 0, r)
        rights = [c for c in a.calls() if c[:2] == ["iam", "put-role-policy"]]
        # ... and the stand-in remembers them, so the second finds nothing to do.
        with open(os.path.join(a.dir, "aws.log"), "w") as fh:
            fh.write("\n".join(json.dumps(c) for c in rights) + "\n")
        r = a.run("setup_cloud.py", "--image", "v1", *APPLY)
        self.assertEqual(r.status, 0, r)
        self.assertIn("Done: 0 to create, 0 to change", r.stdout)
        for c in a.changes():
            self.assertFalse(c[1].startswith(MAKES), "made again: %s" % " ".join(c[:2]))

    def test_it_stops_at_the_first_failure_and_says_what_it_had_made(self):
        a = Account(self)
        r = a.run("setup_cloud.py", *APPLY, FAKE_FAIL="elbv2 create-load-balancer")
        self.assertEqual(r.status, 1, r)
        self.assertEqual(a.named()[-1], "elbv2 create-load-balancer")
        self.assertIn('STOPPED in "The load balancer and the domain\'s names": Boom', r.stdout)
        self.assertIn("the command: aws elbv2 create-load-balancer", r.stdout)
        self.assertRegex(r.stdout, r"Made or changed in this run before it stopped \(\d\d+\)")
        self.assertIn("- create database paperboat-production-db", r.stdout)
        self.assertIn("May be half made, look at it first: load balancer paperboat-production-lb", r.stdout)
        self.assertIn("Nothing was undone", r.stdout)
        self.assertNotIn("Done:", r.stdout)

    def test_a_look_that_fails_is_never_read_as_missing(self):
        a = Account(self)
        r = a.run("setup_cloud.py", *APPLY, FAKE_FAIL="ec2 describe-instances")
        self.assertEqual(r.status, 1, r)
        self.assertNotIn("ec2 run-instances", a.named())
        a = Account(self)
        r = a.run("setup_cloud.py", *APPLY, FAKE_FAIL="rds describe-db-instances")
        self.assertEqual(r.status, 1, r)
        self.assertNotIn("rds create-db-instance", a.named())

    def test_a_wait_that_runs_out_is_asked_again_and_then_reported_as_a_wait(self):
        a = Account(self)
        r = a.run("setup_cloud.py", *APPLY, FAKE_WAIT_RUNS_OUT="rds wait db-instance-available")
        self.assertEqual(r.status, 1, r)
        self.assertEqual(a.named().count("rds wait db-instance-available"), 3)
        self.assertIn("This is a wait that ran out, not a fault.", r.stdout)

    def test_a_database_open_to_the_internet_stops_the_run_whatever_shape_the_rule_has(self):
        shapes = [{"IpProtocol": "tcp", "FromPort": 5432, "ToPort": 5432, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
                  {"IpProtocol": "tcp", "FromPort": 1000, "ToPort": 6000, "Ipv6Ranges": [{"CidrIpv6": "::/0"}]},
                  {"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]   # all traffic: no ports at all
        for rule in shapes:
            a = Account(self)
            a.first(say("ec2 describe-security-groups", {"SecurityGroups": [{"GroupId": "sg-db", "IpPermissions": [rule]}]},
                        has="Values=paperboat-production-database "))
            r = a.run("setup_cloud.py", *APPLY)
            self.assertEqual(r.status, 3, r)
            self.assertIn("lets the whole internet in", r.stdout)
            self.assertNotIn("rds create-db-instance", a.named())
            self.assertNotIn("ec2 revoke-security-group-ingress", a.named())
        # A rule for another port, or for a private range, is not that.
        a = Account(self)
        a.first(say("ec2 describe-security-groups", {"SecurityGroups": [{"GroupId": "sg-db", "IpPermissions": [
            {"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443, "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
            {"IpProtocol": "tcp", "FromPort": 5432, "ToPort": 5432, "IpRanges": [{"CidrIp": "172.31.0.0/16"}]}]}]},
            has="Values=paperboat-production-database "))
        self.assertEqual(a.run("setup_cloud.py").status, 0)

    def test_the_accounts_active_set_of_mail_rules_is_added_to_and_never_switched(self):
        a = Account(self)
        a.first(say("ses describe-active-receipt-rule-set", {"Metadata": {"Name": "someone-elses"}, "Rules": []}))
        a.run("setup_cloud.py", *APPLY)
        self.assertNotIn("ses set-active-receipt-rule-set", a.named())
        self.assertNotIn("ses create-receipt-rule-set", a.named())
        rule = a.call("ses create-receipt-rule")
        self.assertEqual(rule[rule.index("--rule-set-name") + 1], "someone-elses")
        # With none active, one is made and switched on.
        self.assertIn("ses set-active-receipt-rule-set", once("apply")[0].named())

    def test_mail_records_go_on_the_sub_domain_only_and_never_take_over_someone_elses(self):
        a = once("apply")[0]
        batch = json.loads(a.call("route53 change-resource-record-sets", "_amazonses")[5])
        names = [ch["ResourceRecordSet"]["Name"] for ch in batch["Changes"]]
        self.assertEqual(len(names), 5)
        for name in names:
            self.assertTrue(name.endswith("in.paperboat.example"), name)
        # Where the signing keys are published is asked of the cloud, not assumed.
        self.assertIn("k1.dkim.zone.example", json.dumps(batch))
        a = Account(self)
        a.first(say("route53 list-resource-record-sets", [{"Name": "in.paperboat.example.", "Type": "MX",
                                                           "ResourceRecords": [{"Value": "10 mail.other.example"}]}],
                    has="'MX'"))
        r = a.run("setup_cloud.py", *APPLY)
        self.assertEqual(r.status, 3, r)
        self.assertIn("already receives mail somewhere else", r.stdout)
        self.assertNotIn("ses verify-domain-identity", a.named())

    def test_the_public_zone_is_used_and_a_name_pointing_elsewhere_is_shown_as_a_change(self):
        a = Account(self)
        a.first(say("route53 list-resource-record-sets", [{"Name": "api.paperboat.example.", "Type": "A",
                                                           "AliasTarget": {"DNSName": "old.example."}}],
                    has="Name == 'api.paperboat.example.' && Type == 'A'"))
        r = a.run("setup_cloud.py")
        self.assertIn("change   api.paperboat.example points at the load balancer (it pointed at old.example)", r.stdout)
        self.assertIn("create   app.paperboat.example points at the load balancer", r.stdout)
        a.run("setup_cloud.py", *APPLY)
        change = a.call("route53 change-resource-record-sets")
        self.assertEqual(change[change.index("--hosted-zone-id") + 1], "ZONE1")

    def test_the_exit_is_made_only_when_asked_for_and_only_takes_the_route_once_it_forwards(self):
        a = Account(self)
        a.cfg["network"]["exit"] = "none"
        a.cfg["database"]["operator_door"] = False
        a.save()
        a.run("setup_cloud.py", *APPLY)
        for call in ("ec2 run-instances", "ec2 allocate-address", "ec2 create-nat-gateway", "ec2 create-route"):
            self.assertNotIn(call, a.named())
        self.assertIn("ec2 create-vpc-endpoint", a.named())    # the free door to file storage, always
        a = Account(self)
        a.first(say("ssm get-command-invocation", {"Status": "Success", "StandardOutputContent": ""}))
        r = a.run("setup_cloud.py", *APPLY)
        self.assertEqual(r.status, 3, r)
        self.assertIn("never reported that it forwards traffic", r.stdout)
        self.assertNotIn("ec2 create-route", a.named())
        a = Account(self)
        a.cfg["network"]["exit"] = "gateway"
        a.cfg["database"]["operator_door"] = False
        a.save()
        r = a.run("setup_cloud.py", *APPLY)
        self.assertEqual(r.status, 0, r)
        self.assertNotIn("ec2 run-instances", a.named())
        self.assertIn("--nat-gateway-id", a.call("ec2 create-route"))
        self.assertIn("by the hour whatever passes through it", r.stdout)

    def test_a_service_is_made_with_its_settings_as_names_and_left_alone_once_it_runs(self):
        a = once("apply")[0]
        definition = a.call("ecs register-task-definition", "paperboat-production-api")
        container = json.loads(definition[definition.index("--container-definitions") + 1])[0]
        self.assertEqual(container["image"], "registry.example/repo-1:v1")
        self.assertEqual([x["name"] for x in container["secrets"]], ["SESSION_KEY", "EMAIL_SERVICE_KEY", "DB_HOST"])
        for x in container["secrets"]:
            self.assertTrue(x["valueFrom"].endswith(":parameter/paperboat/production/" + x["name"]), x)
        service = a.call("ecs create-service", "paperboat-production-api")
        deploy = json.loads(service[service.index("--deployment-configuration") + 1])
        self.assertEqual(deploy, {"minimumHealthyPercent": 100, "maximumPercent": 150,
                                  "deploymentCircuitBreaker": {"enable": True, "rollback": True}})
        self.assertIn("capacityProvider=FARGATE,base=1,weight=0", service)
        a = Account(self, full)
        a.run("setup_cloud.py", "--image", "v2", *APPLY)
        self.assertNotIn("ecs register-task-definition", a.named())
        self.assertNotIn("ecs create-service", a.named())
        # When changes are being made, a setting the pack itself should have written counts too.
        a = Account(self)
        a.first(say("ssm describe-parameters", {"Parameters": [{"Name": "/paperboat/production/" + x}
                                                              for x in ("SESSION_KEY", "EMAIL_SERVICE_KEY")]}))
        r = a.run("setup_cloud.py", "--image", "v1", *APPLY)
        self.assertIn("service api: these settings must be in the store first: DB_HOST", r.stdout)
        self.assertIsNone(a.call("ecs create-service", "paperboat-production-api"))
        self.assertIsNotNone(a.call("ecs create-service", "paperboat-production-web"))

    def test_a_schedule_whose_target_failed_in_part_is_not_reported_as_set(self):
        a = Account(self)
        a.first(say("events put-targets", {"FailedEntryCount": 1, "FailedEntries": [{"TargetId": "1"}]}))
        r = a.run("setup_cloud.py", *APPLY)
        self.assertEqual(r.status, 3, r)
        self.assertIn("did not take its target", r.stdout)

    def test_the_client_is_asked_for_the_old_one_line_errors_and_no_pager(self):
        a = once("plan")[0]
        with open(os.path.join(a.dir, "env.log")) as fh:
            self.assertEqual(json.loads(fh.readline()), {"AWS_PAGER": "", "AWS_CLI_ERROR_FORMAT": "legacy"})


class Teardown(unittest.TestCase):
    def test_its_plan_is_the_default_and_deletes_nothing(self):
        a = Account(self, full)
        r = a.run("teardown.py")
        self.assertEqual(r.status, 0, r)
        for c in a.calls():
            self.assertTrue(c[1].startswith(READS), " ".join(c[:2]))
        self.assertIn("DELETE   service paperboat-production-api", r.stdout)
        self.assertIn("Nothing was changed.", r.stdout)
        self.assertEqual(a.run("teardown.py", "--offline").status, 2)

    def test_the_database_and_each_store_of_files_stay_without_a_word_of_their_own(self):
        a, r = once("teardown")
        self.assertEqual(r.status, 0, r)
        made = a.named()
        for call in ("rds delete-db-instance", "rds modify-db-instance", "rds delete-db-subnet-group", "s3 rm",
                     "s3api delete-bucket", "logs delete-log-group", "ec2 delete-subnet", "ec2 delete-route-table"):
            self.assertNotIn(call, made)
        self.assertIn("KEPT: the database paperboat-production-db", r.stdout)
        self.assertIn("KEPT: the file store paperboat-uploads-%s-production" % ACCOUNT, r.stdout)
        self.assertIn("Kept with the database: its firewall group", r.stdout)
        deleted = [c[c.index("--group-id") + 1] for c in a.calls() if c[:2] == ["ec2", "delete-security-group"]]
        self.assertEqual(deleted, ["sg-cache", "sg-exit"])
        # What bills by the hour for nothing does go.
        for call in ("ecs delete-service", "elbv2 delete-load-balancer", "ec2 terminate-instances",
                     "ec2 release-address", "elasticache delete-cache-cluster"):
            self.assertIn(call, made)
        # The settings store and the certificate are never touched.
        for call in ("ssm delete-parameter", "acm delete-certificate", "iam delete-open-id-connect-provider"):
            self.assertNotIn(call, made)

    def test_the_word_must_name_that_very_thing(self):
        a = Account(self, full)
        r = a.run("teardown.py", "--delete-database", "paperboat-production", "--delete-storage", "uploads", *APPLY)
        self.assertNotIn("rds delete-db-instance", a.named())
        self.assertNotIn("s3 rm", a.named())
        self.assertIn("KEPT: the database", r.stdout)

    def test_with_its_word_the_database_goes_after_one_last_backup(self):
        a = Account(self, full)
        store = "paperboat-uploads-%s-production" % ACCOUNT
        r = a.run("teardown.py", "--delete-database", "paperboat-production-db", "--delete-storage", store, *APPLY)
        self.assertEqual(r.status, 0, r)
        gone = a.call("rds delete-db-instance")
        self.assertIn("--final-db-snapshot-identifier", gone)
        self.assertNotIn("--skip-final-snapshot", gone)
        self.assertNotIn("--delete-automated-backups", gone)
        made = a.named()
        self.assertLess(made.index("rds modify-db-instance"), made.index("rds delete-db-instance"))
        self.assertLess(made.index("rds wait db-instance-deleted"), made.index("ec2 delete-subnet"))
        self.assertEqual([c[2] for c in a.calls() if c[:2] == ["s3", "rm"]], ["s3://" + store])
        self.assertIn("KEPT: the file store paperboat-exports-%s-production" % ACCOUNT, r.stdout)

    def test_a_name_is_removed_only_while_it_points_at_this_load_balancer(self):
        a = Account(self, full)
        a.first(say("route53 list-resource-record-sets", [{"Name": "api.paperboat.example.", "Type": "A",
                                                           "AliasTarget": {"DNSName": "other.example."}}],
                    has="Name == 'api.paperboat.example.' && Type == 'A'"))
        r = a.run("teardown.py", *APPLY)
        self.assertIn("Kept: the name api.paperboat.example points somewhere else.", r.stdout)
        deletes = [c for c in a.calls() if c[:2] == ["route53", "change-resource-record-sets"]]
        self.assertEqual(len(deletes), 1)
        self.assertIn('"Action":"DELETE"', deletes[0][5])

    def test_it_stops_at_the_first_failure_too(self):
        a = Account(self, full)
        r = a.run("teardown.py", *APPLY, FAKE_FAIL="elbv2 delete-load-balancer")
        self.assertEqual(r.status, 1, r)
        self.assertEqual(a.named()[-1], "elbv2 delete-load-balancer")
        self.assertIn("- delete service paperboat-production-api", r.stdout)


class Settings(unittest.TestCase):
    def test_missing_settings_are_found_before_a_release_and_no_value_is_read(self):
        a = Account(self)
        a.first(say("ssm describe-parameters", {"Parameters": [{"Name": "/paperboat/production/SESSION_KEY"}]}))
        r = a.run("check_settings.py")
        self.assertEqual(r.status, 3, r)
        self.assertFalse(r.json["ready"])
        self.assertIn({"name": "EMAIL_SERVICE_KEY", "who_sets_it": "you"}, r.json["missing"])
        self.assertIn({"name": "DB_HOST", "who_sets_it": "setup"}, r.json["missing"])
        self.assertEqual(r.json["cannot_start"], ["api"])
        self.assertEqual(set(a.named()), {"sts get-caller-identity", "ssm describe-parameters"})
        a = Account(self)
        r = a.run("check_settings.py")
        self.assertEqual((r.status, r.json["ready"], r.json["missing"]), (0, True, []))
        r = a.run("check_settings.py", FAKE_FAIL="ssm describe-parameters")
        self.assertEqual(r.status, 1, r)


class Record(unittest.TestCase):
    def test_what_it_prints_for_the_profile_is_what_the_format_takes(self):
        a = Account(self)
        r = a.run("record.py", "--account", ACCOUNT, "--decision", "docs/decisions/0007-where-it-runs.md")
        self.assertEqual(r.status, 0, r)
        self.assertEqual(a.calls(), [])
        p = k.profile(cloud=r.json["profile"]["cloud"], services=r.json["profile"]["services"])
        sys.path.insert(0, os.path.join(k.ROOT, "profile"))
        import check
        self.assertEqual(check.check_profile(p), [])
        self.assertEqual(r.json["names"]["services"]["api"]["registry"], "paperboat-production-api")
        self.assertIn("Billed even when nobody uses the product", r.json["decision"])


class Configuration(unittest.TestCase):
    def problems(self, **changes):
        return config.check(k.change(example(), changes))

    def test_the_example_is_valid_and_a_field_the_format_lacks_is_an_error(self):
        self.assertEqual(self.problems(), [])
        self.assertIn("databse is not a field this format has", self.problems(databse={})[0])
        self.assertIn("network.exit must be one of", " ".join(self.problems(**{"network.exit": "tunnel"})))
        self.assertIn("region is missing", self.problems(region=None))

    def test_copies_of_the_app_are_counted_against_the_databases_connections(self):
        self.assertEqual(config.connections(example())[:2], (57, 75))
        # At twice the copies during a release, four copies hold 72, and three more for the functions.
        self.assertEqual(self.problems(**{"services.0.max_percent_during_release": 200}), [])
        told = self.problems(**{"services.0.max_percent_during_release": 200, "services.0.database_pool": 19})
        self.assertIn("the database takes 75 connections and this file can open 79", told[0])
        self.assertIn("at_once is needed", " ".join(self.problems(**{"functions.0.at_once": None})))

    def test_lessons_that_are_refused_in_the_file_itself(self):
        self.assertIn("without an s", " ".join(self.problems(**{"functions.0.schedule": "rate(1 days)"})))
        self.assertIn("without an s", " ".join(self.problems(**{"functions.0.schedule": "rate(5 minute)"})))
        self.assertEqual(self.problems(**{"functions.0.schedule": "rate(5 minutes)"}), [])
        self.assertIn("never the domain itself", " ".join(self.problems(**{"email_in.domain": "paperboat.example"})))
        self.assertIn("never the domain itself", " ".join(self.problems(**{"email_in.domain": "in.other.example"})))
        self.assertIn("zero switches backups off", " ".join(self.problems(**{"database.keeps_days": 0})))
        self.assertIn("exactly two", " ".join(self.problems(**{"network.public_zones": ["a", "b", "c"]})))
        self.assertIn("cover two zones", " ".join(self.problems(**{"network.private_subnets.1.zone": "eu-west-1a"})))
        self.assertIn("operator_door needs network.exit", " ".join(self.problems(**{"network.exit": "none"})))
        self.assertIn("longer than 32", " ".join(self.problems(project="a-rather-long-project-name")))
        self.assertIn("neither settings.required nor settings.write",
                      " ".join(self.problems(**{"services.0.settings": ["NOT_LISTED"]})))
        self.assertIn("logs.keep_days must be one of", " ".join(self.problems(**{"logs.keep_days": 10})))

    def test_the_file_holds_no_account_and_every_field_is_explained(self):
        with open(os.path.join(PACK, "README.md")) as fh:
            readme = fh.read()
        for name, _kind, _needed, why in config.FIELDS:
            self.assertRegex(readme, r"(?m)^\| %s \|" % re.escape(name.split(".")[-1]), name)
            self.assertTrue(why.endswith("."), name)
        self.assertNotIn("account", [name for name, _k, _n, _w in config.FIELDS])
        with open(EXAMPLE) as fh:
            self.assertNotRegex(fh.read(), r"\d{12}")


class Door(unittest.TestCase):
    """client.py: the one door to the cloud's client."""

    def test_a_look_may_only_read_and_never_what_would_print_a_secret(self):
        c = client.Cloud("eu-west-1", offline=True)
        self.assertIsNone(c.look("ec2", "describe-vpcs"))
        for call in (("ec2", "create-vpc"), ("s3", "rm", "s3://x"), ("rds", "delete-db-instance")):
            with self.assertRaises(AssertionError):
                c.look(*call)
        for call in (("secretsmanager", "get-secret-value"), ("ssm", "get-parameter", "--name", "x", "--with-decryption"),
                     ("ecr", "get-login-password"), ("ssm", "get-parameters-by-path")):
            with self.assertRaises(AssertionError):
                c.look(*call)
        with self.assertRaises(AssertionError):
            c.change("create", "x", "ec2", "describe-vpcs")

    def test_the_error_code_is_read_from_either_form_of_the_clients_error_line(self):
        for line in ("An error occurred (DBInstanceNotFound) when calling the DescribeDBInstances operation: no",
                     "\naws: [ERROR]: An error occurred (404) when calling the HeadBucket operation: Not Found\nmore",
                     "An error occurred (Throttling) when calling the X operation (reached max retries: 2): slow"):
            self.assertIsNotNone(client.ERROR.search(line), line)
        self.assertEqual(client.ERROR.search("x An error occurred (404) when calling the HeadBucket operation: Not Found")
                         .group(1), "404")

    def test_a_roles_rights_are_compared_on_every_run(self):
        class Stub(client.Cloud):
            have = None

            def look(self, *args, **kw):
                return self.have

        sink = open(os.devnull, "w")
        self.addCleanup(sink.close)
        c = Stub("eu-west-1", out=sink)
        statements = [compute.allow("ReadIt", ["s3:GetObject"], "*")]
        compute.grant(c, "a-role", "a-role", statements)
        self.assertEqual(c.count("create"), 1)
        c.have = {"PolicyDocument": {"Version": "2012-10-17", "Statement": statements}}
        compute.grant(c, "a-role", "a-role", statements)
        self.assertEqual((c.count("create"), c.count("change")), (1, 0))
        c.have = {"PolicyDocument": {"Version": "2012-10-17", "Statement": []}}   # drifted
        compute.grant(c, "a-role", "a-role", statements)
        self.assertEqual(c.count("change"), 1)


class Written(unittest.TestCase):
    """The pack's pages, and what it claims to have checked."""

    def test_the_pages_hold_no_projects_facts_and_name_only_what_exists(self):
        prose.check_no_project_facts(self, PROSE)
        prose.check_commands(self, PROSE)
        prose.check_settings(self, PROSE)
        prose.check_keys(self, PROSE)

    def test_the_code_holds_no_region_no_size_and_no_address_of_its_own(self):
        for path in glob.glob(os.path.join(PACK, "*.py")):
            if os.path.basename(path).startswith("test_"):
                continue   # a test's own stand-in values are not the tools'
            with open(path) as fh:
                text = fh.read()
            for pattern in (r"\b[a-z]{2}-(north|south|east|west|central)[a-z]*-\d\b", r"\b(db|cache)\.[a-z0-9]+\.[a-z0-9]+\b",
                            r"\bt\d[a-z]?\.(nano|micro|small)\b", r"\b\d{12}\b", r"\b\d+\.\d+\.\d+\.\d+/\d+\b"):
                found = [m.group(0) for m in re.finditer(pattern, text) if m.group(0) != "0.0.0.0/0"]
                self.assertEqual(found, [], "%s holds what belongs in the configuration file" % os.path.basename(path))

    def test_every_command_the_tools_issue_is_on_the_list_of_what_was_read_in_the_documentation(self):
        with open(os.path.join(PACK, "verified.json")) as fh:
            verified = json.load(fh)
        self.assertRegex(verified["read_on"], r"^\d{4}-\d\d-\d\d$")
        issued = set()
        def worn(cfg):
            """Everything there, and three things not as setup left them: a stopped
            machine, an exit that is a gateway, a mail permission naming another set."""
            n = config.Names(cfg, ACCOUNT)
            return [say("ec2 describe-instances", {"Reservations": [{"Instances": [
                        {"InstanceId": "i-door", "State": {"Name": "stopped"}}]}]}, has=n.of("door") + " "),
                    say("ec2 describe-nat-gateways", {"NatGateways": [{"NatGatewayId": "nat-1", "State": "available"}]}),
                    say("lambda get-policy", {"Policy": json.dumps({"Statement": [
                        {"Sid": "incoming-mail", "Condition": {"ArnLike": {"AWS:SourceArn": "another-set"}}}]})}),
                    say("events describe-rule", {"Name": "x"}), say("ses describe-receipt-rule", {"Rule": {}}),
                    ] + full(cfg)

        for world, cfg_change in ((empty, {}), (empty, {"network.exit": "gateway", "database.operator_door": False}),
                                  (full, {}), (worn, {})):
            a = Account(self, world, k.change(example(), cfg_change))
            a.run("setup_cloud.py", "--image", "v1", *APPLY)
            a.run("check_settings.py")
            a.run("teardown.py", "--delete-database", "paperboat-production-db", "--delete-logs", "--delete-storage",
                  "paperboat-uploads-%s-production" % ACCOUNT, *APPLY)
            issued |= set(a.named())
        self.assertGreater(len(issued), 120)
        self.assertEqual(sorted(issued - set(verified["commands"])), [], "issued, and not on the list")
        self.assertEqual(sorted(set(verified["commands"]) - issued), [], "on the list, and never issued in a test")
        for call, note in verified["commands"].items():
            self.assertTrue(note.startswith("documented"), call)


if __name__ == "__main__":
    unittest.main()
