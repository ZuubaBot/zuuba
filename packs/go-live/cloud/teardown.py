#!/usr/bin/env python3
"""teardown: take one environment down again. Separate from setup on purpose.

  teardown.py --config FILE                    the plan: looks, deletes nothing,
                                               prints what would go and what stays
  teardown.py --config FILE --apply --account NUMBER
                                               delete, in that account and no other

  --delete-database NAME    also delete the database of exactly that name,
                            after one last backup of it is taken
  --delete-storage NAME     also delete that store of files and everything in
                            it (give it once for each store, by its full name)
  --delete-logs             also delete the logs
  --access NAME, --commands as in setup_cloud.py

Without its own word, the database stays, each store of files stays, and so
does everything they stand on. Kept in every case, and said so: the settings
store (it holds what you typed in), the certificate, the domain's zone and its
mail records, and the account's trust in the code host. Other environments may
share them.

Exit codes as setup_cloud.py.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import compute  # noqa: E402
import config  # noqa: E402
import foundation  # noqa: E402
import setup_cloud  # noqa: E402
from client import CloudError, Pending, Refused  # noqa: E402


def gone(c, what, *args, **kw):
    return c.change("delete", what, *args, **kw)


def services(c, cfg, s, n):
    live = []
    for svc in cfg.get("services", []):
        name = n.of(svc["name"])
        found = c.look("ecs", "describe-services", "--cluster", n.base, "--services", name,
                       missing=("ClusterNotFoundException",))
        if [x for x in (found or {}).get("services", []) if x.get("status") == "ACTIVE"]:
            gone(c, "service %s and every copy of it" % name, "ecs", "delete-service", "--cluster", n.base,
                 "--service", name, "--force")
            live.append(name)
    if live:
        c.wait("until the services have stopped", "ecs", "wait", "services-inactive", "--cluster", n.base,
               "--services", *live)
    found = c.look("ecs", "describe-clusters", "--clusters", n.base)
    if [x for x in (found or {}).get("clusters", []) if x.get("status") == "ACTIVE"]:
        gone(c, "container cluster %s" % n.base, "ecs", "delete-cluster", "--cluster", n.base)


def load_balancer(c, cfg, s, n):
    found = c.look("elbv2", "describe-load-balancers", "--names", n.of("lb"), missing=("LoadBalancerNotFound",))
    lb = found["LoadBalancers"][0] if found else None
    for svc in cfg.get("services", []):
        # Only a name that still points at this load balancer is removed, and
        # with exactly the record that is there.
        have = foundation.record_at(c, s, svc["host"], "A")
        at = ((have or {}).get("AliasTarget") or {}).get("DNSName", "").rstrip(".").lower()
        if have and lb and at.endswith(lb["DNSName"].lower()):
            foundation.records(c, s, "delete", "the name %s (it points at this load balancer)" % svc["host"],
                               [{"Action": "DELETE", "ResourceRecordSet": have}])
        elif have:
            c.note("Kept: the name %s points somewhere else." % svc["host"])
    if lb:
        arn = lb["LoadBalancerArn"] if lb else Pending("<the load balancer>")
        gone(c, "load balancer %s, with its doors and rules" % n.of("lb"), "elbv2", "delete-load-balancer",
             "--load-balancer-arn", arn)
        c.wait("until the load balancer is gone", "elbv2", "wait", "load-balancers-deleted",
               "--load-balancer-arns", arn)
    for svc in cfg.get("services", []):
        found = c.look("elbv2", "describe-target-groups", "--names", n.of(svc["name"]), missing=("TargetGroupNotFound",))
        if found:
            gone(c, "where the load balancer sent %s" % svc["host"], "elbv2", "delete-target-group",
                 "--target-group-arn", found["TargetGroups"][0]["TargetGroupArn"] if found else Pending("<target>"))


def functions(c, cfg, s, n):
    mail = cfg.get("email_in")
    if mail:
        active = c.look("ses", "describe-active-receipt-rule-set")
        active = ((active or {}).get("Metadata") or {}).get("Name")
        if active and c.look("ses", "describe-receipt-rule", "--rule-set-name", active, "--rule-name", n.of("mail-in"),
                             missing=("RuleDoesNotExist", "RuleSetDoesNotExist")) is not None:
            gone(c, "the rule that receives mail for %s (the set of rules stays)" % mail["domain"], "ses",
                 "delete-receipt-rule", "--rule-set-name", active, "--rule-name", n.of("mail-in"))
        c.note("Kept: the mail records of %s and its entry at the mail service. Remove them by hand if the "
               "sub-domain is given up." % mail["domain"])
    for fn in cfg.get("functions", []):
        name = n.of(fn["name"])
        if fn.get("schedule"):
            rule = n.of(fn["name"] + "-schedule")
            if c.look("events", "describe-rule", "--name", rule, missing=("ResourceNotFoundException",)) is not None:
                gone(c, "the schedule of %s" % name, "events", "remove-targets", "--rule", rule, "--ids", "1")
                gone(c, "the schedule's rule %s" % rule, "events", "delete-rule", "--name", rule)
        if c.look("lambda", "get-function-configuration", "--function-name", name,
                  missing=("ResourceNotFoundException",)) is not None:
            gone(c, "function %s" % name, "lambda", "delete-function", "--function-name", name)


def registry(c, cfg, s, n):
    for svc in cfg.get("services", []):
        name = n.repository(svc["name"])
        if c.look("ecr", "describe-repositories", "--repository-names", name,
                  missing=("RepositoryNotFoundException",)) is not None:
            gone(c, "image registry %s and the images in it (they can be built again from the code)" % name,
                 "ecr", "delete-repository", "--repository-name", name, "--force")


def machines(c, cfg, s, n):
    """The exit and the operator's door: the things that bill by the hour for nothing."""
    name = n.of("exit")
    table = s.get("private_table")
    target = compute.way_out(c, s) if table else None
    ours = []
    found = c.look("ec2", "describe-nat-gateways", "--filter", "Name=vpc-id,Values=%s" % s["vpc"],
                   "Name=tag:Name,Values=%s" % name, "Name=state,Values=pending,available")
    for gateway in (found or {}).get("NatGateways", []):
        ours.append(gateway["NatGatewayId"])
        gone(c, "the exit gateway", "ec2", "delete-nat-gateway", "--nat-gateway-id", gateway["NatGatewayId"])
        c.wait("until the exit gateway is gone", "ec2", "wait", "nat-gateway-deleted", "--nat-gateway-ids",
               gateway["NatGatewayId"])
    for key, what in (("exit", "the exit machine"), ("door", "the operator's door")):
        found = c.look("ec2", "describe-instances", "--filters", "Name=tag:Name,Values=%s" % n.of(key),
                       "Name=instance-state-name,Values=pending,running,stopping,stopped")
        for instance in [i for r in (found or {}).get("Reservations", []) for i in r["Instances"]]:
            ours.append(instance["InstanceId"])
            gone(c, what, "ec2", "terminate-instances", "--instance-ids", instance["InstanceId"])
            c.wait("until %s is gone" % what, "ec2", "wait", "instance-terminated", "--instance-ids",
                   instance["InstanceId"])
        profile = c.look("iam", "get-instance-profile", "--instance-profile-name", n.of(key), missing=("NoSuchEntity",))
        if profile is not None:
            for r in profile["InstanceProfile"].get("Roles", []):
                gone(c, "%s's identity lets go of its role" % what, "iam", "remove-role-from-instance-profile",
                     "--instance-profile-name", n.of(key), "--role-name", r["RoleName"])
            gone(c, "%s's identity" % what, "iam", "delete-instance-profile", "--instance-profile-name", n.of(key))
        role(c, n.of(key))
    if target in ours:
        gone(c, "the private subnets' way out", "ec2", "delete-route", "--route-table-id", table,
             "--destination-cidr-block", "0.0.0.0/0")
    found = c.look("ec2", "describe-addresses", "--filters", "Name=tag:Name,Values=%s" % name)
    for address in (found or {}).get("Addresses", []):
        gone(c, "the fixed public address", "ec2", "release-address", "--allocation-id", address["AllocationId"])


def role(c, name):
    if c.look("iam", "get-role", "--role-name", name, missing=("NoSuchEntity",)) is None:
        return
    for policy in c.look("iam", "list-attached-role-policies", "--role-name", name)["AttachedPolicies"]:
        gone(c, "%s loses the standard rights %s" % (name, policy["PolicyName"]), "iam", "detach-role-policy",
             "--role-name", name, "--policy-arn", policy["PolicyArn"])
    for policy in c.look("iam", "list-role-policies", "--role-name", name)["PolicyNames"]:
        gone(c, "%s loses its rights %s" % (name, policy), "iam", "delete-role-policy", "--role-name", name,
             "--policy-name", policy)
    gone(c, "role %s" % name, "iam", "delete-role", "--role-name", name)


def roles(c, cfg, s, n):
    names = ["start"] if cfg.get("services") else []
    names += [x["name"] for x in cfg.get("services", []) + cfg.get("functions", [])]
    names += ["release"] if cfg.get("deploy") else []
    for name in names:
        role(c, n.of(name))
    if cfg.get("deploy"):
        c.note("Kept: the account's trust in the code host's sign-in. Other projects in the account may use it.")


def cache(c, cfg, s, n):
    name = n.of("cache")
    if c.look("elasticache", "describe-cache-clusters", "--cache-cluster-id", name,
              missing=("CacheClusterNotFound",)) is not None:
        gone(c, "cache %s (everything in a cache can be rebuilt)" % name, "elasticache", "delete-cache-cluster",
             "--cache-cluster-id", name)
        c.wait("until the cache is gone", "elasticache", "wait", "cache-cluster-deleted", "--cache-cluster-id", name)
    if c.look("elasticache", "describe-cache-subnet-groups", "--cache-subnet-group-name", name,
              missing=("CacheSubnetGroupNotFoundFault",)) is not None:
        gone(c, "the cache's place in the private subnets", "elasticache", "delete-cache-subnet-group",
             "--cache-subnet-group-name", name)


def database(c, cfg, s, n, word):
    """Returns whether the database is gone, or going."""
    name = n.of("db")
    found = c.look("rds", "describe-db-instances", "--db-instance-identifier", name, missing=("DBInstanceNotFound",))
    if found is not None and word != name:
        c.note("KEPT: the database %s, and everything it stands on. To delete it too, add --delete-database %s. "
               "It goes on billing by the hour until then." % (name, name))
        return False
    if found is not None:
        if found["DBInstances"][0].get("DeletionProtection"):
            gone(c, "the database's protection from deletion", "rds", "modify-db-instance",
                 "--db-instance-identifier", name, "--no-deletion-protection", "--apply-immediately")
        gone(c, "DATABASE %s AND ALL ITS DATA, after one last backup named %s-last-%s" % (name, name, s["run"]),
             "rds", "delete-db-instance", "--db-instance-identifier", name,
             "--final-db-snapshot-identifier", "%s-last-%s" % (name, s["run"]), "--no-delete-automated-backups")
        c.wait("until the database is gone (minutes)", "rds", "wait", "db-instance-deleted",
               "--db-instance-identifier", name)
        c.note("The last backup of the database is kept, and billed by its size, until you delete it yourself.")
    if c.look("rds", "describe-db-subnet-groups", "--db-subnet-group-name", name,
              missing=("DBSubnetGroupNotFoundFault",)) is not None:
        gone(c, "the database's place in the private subnets", "rds", "delete-db-subnet-group",
             "--db-subnet-group-name", name)
    return True


def storage(c, cfg, s, n, words):
    names = [n.bucket(spec["name"]) for spec in cfg.get("storage", [])]
    names += [n.bucket("mail-in")] if cfg.get("email_in") else []
    for name in names:
        if c.look("s3api", "head-bucket", "--bucket", name, missing=("404",)) is None:
            continue
        if name not in words:
            c.note("KEPT: the file store %s and everything in it. To delete it too, add --delete-storage %s."
                   % (name, name))
            continue
        gone(c, "EVERY FILE in %s" % name, "s3", "rm", "s3://%s" % name, "--recursive")
        gone(c, "file store %s" % name, "s3api", "delete-bucket", "--bucket", name)


def logs(c, cfg, s, n, word):
    names = [n.log_group(x["name"]) for x in cfg.get("services", [])]
    names += [n.function_log_group(x["name"]) for x in cfg.get("functions", [])]
    for name in names:
        found = c.look("logs", "describe-log-groups", "--log-group-name-prefix", name)
        if not [g for g in (found or {}).get("logGroups", []) if g["logGroupName"] == name]:
            continue
        if word:
            gone(c, "logs %s" % name, "logs", "delete-log-group", "--log-group-name", name)
        else:
            c.note("Kept: logs %s. They empty by themselves after %d days; --delete-logs removes them now."
                   % (name, cfg["logs"]["keep_days"]))


def network(c, cfg, s, n, database_gone):
    """Firewall groups, the private subnets and their route table: last,
    because everything else stood on them."""
    keys = ["cache", "database", "exit", "door", "functions", "app", "lb"]
    if not database_gone:
        # The database's group names these as who may reach it, and the database sits in the subnets.
        c.note("Kept with the database: its firewall group, every group that one leans on (the containers', the "
               "functions', the door's and the load balancer's), the private subnets and their route table.")
        keys = ["cache", "exit"]
    for key in keys:
        found = c.look("ec2", "describe-security-groups", "--filters", "Name=group-name,Values=%s" % n.of(key),
                       "Name=vpc-id,Values=%s" % s["vpc"])
        for g in (found or {}).get("SecurityGroups", []):
            gone(c, "firewall group %s" % n.of(key), "ec2", "delete-security-group", "--group-id", g["GroupId"])
    if not database_gone or not s.get("private_table"):
        return
    for spec in cfg["network"]["private_subnets"]:
        found = c.look("ec2", "describe-subnets", "--filters", "Name=vpc-id,Values=%s" % s["vpc"],
                       "Name=cidr-block,Values=%s" % spec["cidr"])
        for subnet in (found or {}).get("Subnets", []):
            gone(c, "private subnet %s" % spec["cidr"], "ec2", "delete-subnet", "--subnet-id", subnet["SubnetId"])
    service = "com.amazonaws.%s.s3" % cfg["region"]
    found = c.look("ec2", "describe-vpc-endpoints", "--filters", "Name=vpc-id,Values=%s" % s["vpc"],
                   "Name=service-name,Values=%s" % service, "Name=vpc-endpoint-type,Values=Gateway")
    for door in (found or {}).get("VpcEndpoints", []):
        if s["private_table"] in door.get("RouteTableIds", []):
            gone(c, "the private route table's use of the door to file storage (the door itself stays: it is free "
                 "and may be shared)", "ec2", "modify-vpc-endpoint", "--vpc-endpoint-id", door["VpcEndpointId"],
                 "--remove-route-table-ids", s["private_table"])
    gone(c, "route table %s" % n.of("private"), "ec2", "delete-route-table", "--route-table-id", s["private_table"])


def run(c, cfg, args, s):
    import time
    s["run"] = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    c.step("1. Who and where")
    foundation.account(c, cfg, s, args.account)
    n = config.Names(cfg, s["account"])
    c.info("account %s, region %s, project %s, environment %s" % (s["account"], cfg["region"], n.project, n.environment))
    foundation.default_network(c, cfg, s)
    if cfg.get("domain"):
        foundation.zone(c, cfg, s)
    found = c.look("ec2", "describe-route-tables", "--filters", "Name=vpc-id,Values=%s" % s["vpc"],
                   "Name=tag:Name,Values=%s" % n.of("private"))
    tables = (found or {}).get("RouteTables", [])
    s["private_table"] = tables[0]["RouteTableId"] if tables else None
    s["private_routes"] = tables[0]["Routes"] if tables else []
    state = {}
    order = [
        ("What customers reach: services, the load balancer, its names", [services, load_balancer]),
        ("Functions, incoming mail, the image registry", [functions, registry]),
        ("What bills by the hour for nothing: the exit and the door", [machines]),
        ("The cache", [cache] if cfg.get("cache") else []),
        ("The database", [lambda *a: state.update(db=database(*a, args.delete_database))]
         if cfg.get("database") else []),
        ("File storage", [lambda *a: storage(*a, args.delete_storage or [])]),
        ("Logs", [lambda *a: logs(*a, args.delete_logs)]),
        ("Roles", [roles]),
        ("The network", [lambda *a: network(*a, state.get("db", True))]),
    ]
    for number, (title, parts) in enumerate(order, 2):
        if not parts:
            continue
        c.step("%d. %s" % (number, title))
        s["step"] = title
        before = len(c.lines)
        for fn in parts:
            fn(c, cfg, s, n)
        if len(c.lines) == before:
            c.info("nothing to delete")
    c.note("Kept: every setting in the store (it holds what you typed in), the certificate, and the old "
           "descriptions of how a copy of each service runs, which cost nothing.")


def main(argv=None):
    ap = setup_cloud.parser()
    ap.description = __doc__
    ap.add_argument("--delete-database")
    ap.add_argument("--delete-storage", action="append")
    ap.add_argument("--delete-logs", action="store_true")
    args = ap.parse_args(argv)
    if args.offline:
        sys.stderr.write("teardown has no --offline: what it would delete is whatever it finds\n")
        return 2
    cfg, c = setup_cloud.start(args, "Teardown")
    s = {}
    try:
        run(c, cfg, args, s)
    except Refused as e:
        setup_cloud.stopped(c, s, "refused: %s" % e)
        return 3
    except CloudError as e:
        setup_cloud.stopped(c, s, e)
        return 1
    setup_cloud.summary(c, args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
