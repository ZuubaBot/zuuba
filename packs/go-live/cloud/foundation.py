"""foundation: what everything else stands on. The account, the steps that
take time, the private network, the database, the cache, file storage, logs
and the settings store.

Each function looks first and makes only what is missing. Read from top to
bottom, this file and compute.py are the whole of what the pack creates.
rules.md gives the reason behind each choice that looks odd.

Standard library only; runs on Python 3.9.
"""

from client import CloudError, Pending, Refused, j, pending, tags

WORLD = ("0.0.0.0/0", "::/0")
DB_PORT, CACHE_PORT = 5432, 6379


# --- who and where ---

def account(c, cfg, s, expected=None):
    me = c.look("sts", "get-caller-identity")
    s["account"] = me["Account"] if me else Pending("<this account>")
    if c.apply and s["account"] != expected:
        # A stale sign-in to another account is the cheapest way to build in the wrong place.
        raise Refused("this access belongs to account %s, and --account names %s" % (s["account"], expected))


def default_network(c, cfg, s):
    found = c.look("ec2", "describe-vpcs", "--filters", "Name=is-default,Values=true")
    if found is None:
        s["vpc"], s["public_subnets"] = Pending("<the default network>"), [Pending("<public subnet>")] * 2
        return
    if not found.get("Vpcs"):
        raise Refused("this account has no default network in %s: the pack builds inside it" % cfg["region"])
    s["vpc"] = found["Vpcs"][0]["VpcId"]
    zones = ",".join(cfg["network"]["public_zones"])
    subnets = c.look("ec2", "describe-subnets", "--filters", "Name=vpc-id,Values=%s" % s["vpc"],
                     "Name=default-for-az,Values=true", "Name=availability-zone,Values=%s" % zones)["Subnets"]
    if len(subnets) != 2:
        raise Refused("expected one default subnet in each of %s, found %d" % (zones, len(subnets)))
    s["public_subnets"] = sorted(sub["SubnetId"] for sub in subnets)


def zone(c, cfg, s):
    """The domain's records. The zone is the user's to create and to point the
    domain at: the pack only writes records into it."""
    name = cfg["domain"]["zone"] + "."
    found = c.look("route53", "list-hosted-zones-by-name", "--dns-name", name)
    if found is None:
        s["zone"] = Pending("<the zone of %s>" % cfg["domain"]["zone"])
        return
    # The public zone: a private one of the same name answers nothing on the internet.
    ids = [z["Id"] for z in found.get("HostedZones", [])
           if z["Name"] == name and not z.get("Config", {}).get("PrivateZone")]
    if not ids:
        raise Refused("no public zone for %s in this account. Creating it, and pointing the domain at it at the "
                      "registrar, is yours to do" % cfg["domain"]["zone"])
    s["zone"] = ids[0].replace("/hostedzone/", "")


def records(c, s, kind, what, changes):
    return c.change(kind, what, "route53", "change-resource-record-sets", "--hosted-zone-id", s["zone"],
                    "--change-batch", j({"Changes": changes}))


def upsert(name, kind, values, ttl=300):
    return {"Action": "UPSERT", "ResourceRecordSet": {"Name": name, "Type": kind, "TTL": ttl,
                                                      "ResourceRecords": [{"Value": v} for v in values]}}


def record_at(c, s, name, kind):
    """The record of that name and type, or None. The whole zone is listed and
    the one record picked out here: a listing that "starts at" a name hands
    back the next record when the one asked for is not there."""
    if pending(s["zone"]):
        return None
    found = c.look("route53", "list-resource-record-sets", "--hosted-zone-id", s["zone"],
                   "--query", "ResourceRecordSets[?Name == '%s.' && Type == '%s']" % (name, kind))
    return found[0] if found else None


# --- the steps that take time: started first, finished later ---

def certificate(c, cfg, s, n):
    """Ask for the certificate and prove the domain is ours by a record.
    Issuing takes minutes to hours and no work shortens it."""
    name = cfg["domain"]["certificate_name"]
    found = c.look("acm", "list-certificates", "--certificate-statuses", "PENDING_VALIDATION", "ISSUED")
    for cert in (found or {}).get("CertificateSummaryList", []):
        if cert["DomainName"] == name:
            s["certificate"] = cert["CertificateArn"]
            break
    else:
        s["certificate"] = c.change("create", "certificate for %s" % name, "acm", "request-certificate",
                                    "--domain-name", name, "--validation-method", "DNS")["CertificateArn"]
    proof = None
    for _ in range(12 if c.apply else 1):    # the proof to publish appears a few seconds after the request
        about = c.look("acm", "describe-certificate", "--certificate-arn", s["certificate"])
        if about is None:
            break
        about = about["Certificate"]
        s["certificate_issued"] = about.get("Status") == "ISSUED"
        proof = (about.get("DomainValidationOptions") or [{}])[0].get("ResourceRecord")
        if proof or s["certificate_issued"]:
            break
        c.sleep()
    if s.get("certificate_issued"):
        return
    if proof:
        records(c, s, "ensure", "the record that proves %s is yours" % cfg["domain"]["zone"],
                [upsert(proof["Name"], proof["Type"], [proof["Value"]])])
    elif c.apply:
        raise Refused("the certificate was asked for, and the record that proves the domain never appeared")
    else:
        records(c, s, "create", "the record that proves %s is yours" % cfg["domain"]["zone"],
                [upsert(Pending("<name>"), "CNAME", [Pending("<value>")])])


def mail_identity(c, cfg, s, n):
    """Tell the mail service the sub-domain is ours. Checking takes minutes,
    sometimes days; the rule that receives mail is made at the end."""
    domain = cfg["email_in"]["domain"]
    status = c.look("ses", "get-identity-verification-attributes", "--identities", domain)
    status = ((status or {}).get("VerificationAttributes") or {}).get(domain, {}).get("VerificationStatus")
    s["mail_verified"] = status == "Success"
    if s["mail_verified"]:
        return
    mx = record_at(c, s, domain, "MX")
    ours = "10 inbound-smtp.%s.amazonaws.com" % cfg["region"]
    if mx and [r["Value"] for r in mx.get("ResourceRecords", [])] != [ours]:
        # Someone else already receives mail there. Never take it over.
        raise Refused("%s already receives mail somewhere else. Settle that by hand first" % domain)
    token = c.change("ensure" if status else "create", "the sub-domain %s at the mail service" % domain,
                     "ses", "verify-domain-identity", "--domain", domain)["VerificationToken"]
    keys = c.change("ensure", "signing keys for mail from %s" % domain,
                    "ses", "verify-domain-dkim", "--domain", domain)["DkimTokens"]
    keys = list(keys) or [Pending("<key %d>" % number) for number in (1, 2, 3)]
    # Where the keys are published differs from region to region: ask, never assume.
    about = c.look("sesv2", "get-email-identity", "--email-identity", domain, missing=("NotFoundException",))
    signing = ((about or {}).get("DkimAttributes") or {}).get("SigningHostedZone") or "dkim.amazonses.com"
    changes = [upsert("_amazonses." + domain, "TXT", ['"%s"' % token])]
    changes += [upsert("%s._domainkey.%s" % (k, domain), "CNAME", ["%s.%s" % (k, signing)]) for k in keys]
    changes.append(upsert(domain, "MX", [ours]))
    for change in changes:   # nothing outside the sub-domain is ever written
        name = change["ResourceRecordSet"]["Name"]
        assert name == domain or name.endswith("." + domain), name
    records(c, s, "ensure", "mail records on %s only (the main domain's mail is not touched)" % domain, changes)


# --- the private network ---

def private_network(c, cfg, s, n):
    net, vpc = cfg["network"], s["vpc"]
    # The route table first, so a new subnet never sits, even for a moment, on
    # the main table, whose way out is the open internet.
    name = n.of("private")
    found = c.look("ec2", "describe-route-tables", "--filters", "Name=vpc-id,Values=%s" % vpc,
                   "Name=tag:Name,Values=%s" % name)
    tables = (found or {}).get("RouteTables", [])
    s["private_routes"] = tables[0]["Routes"] if tables else []
    s["private_table"] = tables[0]["RouteTableId"] if tables else c.change(
        "create", "route table %s, with no way out to the internet" % name, "ec2", "create-route-table",
        "--vpc-id", vpc, "--tag-specifications", tags("route-table", name))["RouteTable"]["RouteTableId"]
    s["private_subnets"], s["private_cidrs"] = [], []
    for spec in net["private_subnets"]:
        found = c.look("ec2", "describe-subnets", "--filters", "Name=vpc-id,Values=%s" % vpc,
                       "Name=cidr-block,Values=%s" % spec["cidr"])
        subnets = (found or {}).get("Subnets", [])
        label = "private subnet %s in %s" % (spec["cidr"], spec["zone"])
        if subnets:
            sid = subnets[0]["SubnetId"]
            if subnets[0]["AvailabilityZone"] != spec["zone"]:
                raise Refused("%s exists, in %s" % (spec["cidr"], subnets[0]["AvailabilityZone"]))
        else:
            sid = c.change("create", label, "ec2", "create-subnet", "--vpc-id", vpc, "--cidr-block", spec["cidr"],
                           "--availability-zone", spec["zone"], "--tag-specifications",
                           tags("subnet", n.of("private-" + spec["zone"][-1])))["Subnet"]["SubnetId"]
            c.change("ensure", "%s gives nothing a public address" % label, "ec2", "modify-subnet-attribute",
                     "--subnet-id", sid, "--no-map-public-ip-on-launch")
        tied = c.look("ec2", "describe-route-tables", "--filters", "Name=association.subnet-id,Values=%s" % sid)
        tied = [t["RouteTableId"] for t in (tied or {}).get("RouteTables", [])]
        if not tied:
            c.change("create", "%s uses the private route table" % label, "ec2", "associate-route-table",
                     "--route-table-id", s["private_table"], "--subnet-id", sid)
        elif tied != [s["private_table"]]:
            raise Refused("%s is tied to another route table (%s). The pack does not move it" % (label, tied[0]))
        s["private_subnets"].append(sid)
        s["private_cidrs"].append(spec["cidr"])
    # File storage through a door of its own: free, and it keeps file traffic
    # off the paid exit.
    service = "com.amazonaws.%s.s3" % cfg["region"]
    found = c.look("ec2", "describe-vpc-endpoints", "--filters", "Name=vpc-id,Values=%s" % vpc,
                   "Name=service-name,Values=%s" % service, "Name=vpc-endpoint-type,Values=Gateway")
    doors = (found or {}).get("VpcEndpoints", [])
    if not doors:
        c.change("create", "a free door from the private subnets to file storage", "ec2", "create-vpc-endpoint",
                 "--vpc-id", vpc, "--vpc-endpoint-type", "Gateway", "--service-name", service,
                 "--route-table-ids", s["private_table"])
    elif s["private_table"] not in doors[0].get("RouteTableIds", []):
        c.change("change", "the door to file storage also serves the private route table", "ec2",
                 "modify-vpc-endpoint", "--vpc-endpoint-id", doors[0]["VpcEndpointId"],
                 "--add-route-table-ids", s["private_table"])


def group(c, s, n, key, what):
    """One security group: who may talk to a thing. Made with nothing let in."""
    name = n.of(key)
    found = c.look("ec2", "describe-security-groups", "--filters", "Name=group-name,Values=%s" % name,
                   "Name=vpc-id,Values=%s" % s["vpc"])
    groups = (found or {}).get("SecurityGroups", [])
    if groups:
        s["groups"][key], s["rules"][key] = groups[0]["GroupId"], groups[0].get("IpPermissions", [])
    else:
        s["groups"][key] = c.change("create", "firewall group %s: %s" % (name, what), "ec2", "create-security-group",
                                    "--group-name", name, "--description", what, "--vpc-id", s["vpc"])["GroupId"]
        s["rules"][key] = []


def covers(rule, port):
    if rule.get("IpProtocol") == "-1":     # all traffic: such a rule carries no ports at all
        return True
    return rule.get("FromPort") is not None and rule["FromPort"] <= port <= rule.get("ToPort", rule["FromPort"])


def open_to_world(rules, port):
    """Every rule that lets the whole internet reach `port`: the exact port, a
    range holding it, or all traffic; old-style addresses and new."""
    return [r for r in rules if covers(r, port) and (
        any(x.get("CidrIp") in WORLD for x in r.get("IpRanges", []))
        or any(x.get("CidrIpv6") in WORLD for x in r.get("Ipv6Ranges", [])))]


def let_in(c, s, n, into, port, source, why):
    """Let `source` (another group's key, or an address range) reach `port`."""
    is_range = "/" in source
    for rule in s["rules"][into]:
        if (port and not covers(rule, port)) or (not port and rule.get("IpProtocol") != "-1"):
            continue
        if is_range and any(x.get("CidrIp") == source for x in rule.get("IpRanges", [])):
            return
        if not is_range and any(x.get("GroupId") == s["groups"][source] for x in rule.get("UserIdGroupPairs", [])):
            return
    rule = {"IpProtocol": "tcp", "FromPort": port, "ToPort": port} if port else {"IpProtocol": "-1"}
    if is_range:
        rule["IpRanges"] = [{"CidrIp": source, "Description": why}]
    else:
        rule["UserIdGroupPairs"] = [{"GroupId": s["groups"][source], "Description": why}]
    c.change("create", "let %s reach %s on %s" % (source if is_range else n.of(source), n.of(into),
                                                  "port %d" % port if port else "every port"),
             "ec2", "authorize-security-group-ingress", "--group-id", s["groups"][into], "--ip-permissions", j([rule]))


def firewall(c, cfg, s, n):
    """Only the load balancer is public. Everything else is reached by naming
    the group that may reach it, never an address range."""
    s["groups"], s["rules"] = {}, {}
    services, functions, db = cfg.get("services", []), cfg.get("functions", []), cfg.get("database")
    inside = any(f["reaches_database"] for f in functions)
    if services:
        group(c, s, n, "lb", "the load balancer, open to the internet")
        group(c, s, n, "app", "the containers, reached only from the load balancer")
        for port in (80, 443):
            let_in(c, s, n, "lb", port, "0.0.0.0/0", "the internet")
        for svc in services:
            let_in(c, s, n, "app", svc["port"], "lb", "load balancer")
    if inside:
        group(c, s, n, "functions", "functions inside the private network; nothing reaches them")
    if db and db["operator_door"]:
        group(c, s, n, "door", "the operator's door; nothing reaches it from outside")
    if cfg["network"]["exit"] == "instance":
        group(c, s, n, "exit", "the exit machine, reached only from the private subnets")
        for cidr in s["private_cidrs"]:
            let_in(c, s, n, "exit", 0, cidr, "private subnet")
    for key, port, wanted in (("database", DB_PORT, db), ("cache", CACHE_PORT, cfg.get("cache"))):
        if not wanted:
            continue
        group(c, s, n, key, "the %s, reached only from the app" % key)
        hole = open_to_world(s["rules"][key], port)
        if hole:
            raise Refused("the %s's firewall group lets the whole internet in: %s. Close that rule first; "
                          "the pack removes nothing by itself" % (key, j(hole)))
        if services:
            let_in(c, s, n, key, port, "app", "containers")
        if key == "database":
            if inside:
                let_in(c, s, n, key, port, "functions", "functions")
            if db["operator_door"]:
                let_in(c, s, n, key, port, "door", "operator door")


# --- the database and the cache ---

def database(c, cfg, s, n):
    """Start the database. From its first day it is private, encrypted, backed
    up and protected from deletion. It takes minutes to appear; the run goes on
    and comes back to it (database_ready)."""
    db, name = cfg["database"], n.of("db")
    if c.look("rds", "describe-db-subnet-groups", "--db-subnet-group-name", name,
              missing=("DBSubnetGroupNotFoundFault",)) is None:
        c.change("create", "the database's place in the private subnets", "rds", "create-db-subnet-group",
                 "--db-subnet-group-name", name, "--db-subnet-group-description", "%s database" % n.base,
                 "--subnet-ids", *s["private_subnets"])
    found = c.look("rds", "describe-db-instances", "--db-instance-identifier", name, missing=("DBInstanceNotFound",))
    if found is not None:
        s["database"] = found["DBInstances"][0]
        drift(c, db, s["database"])
        return
    bills = "by the hour, and its disk and backups by size" + (", twice over with the standby" if db["standby"] else "")
    s["database"] = c.change(
        "create", "database %s (PostgreSQL %s, %s): private, encrypted, %d days of backups%s"
        % (name, db["engine_version"], db["size"], db["keeps_days"],
           ", protected from deletion" if db["deletion_protection"] else ""),
        "rds", "create-db-instance", "--db-instance-identifier", name, "--engine", "postgres",
        "--engine-version", db["engine_version"], "--db-instance-class", db["size"],
        "--allocated-storage", db["storage_gb"], "--db-name", db["name"],
        "--master-username", db["user"],
        # The cloud makes the password and keeps it in its own secret store.
        # It never passes through this tool, a command line or a file.
        "--manage-master-user-password",
        "--vpc-security-group-ids", s["groups"]["database"], "--db-subnet-group-name", name,
        "--no-publicly-accessible",
        # Cannot be switched on later without rebuilding the database.
        "--storage-encrypted",
        "--backup-retention-period", db["keeps_days"], "--copy-tags-to-snapshot",
        "--deletion-protection" if db["deletion_protection"] else "--no-deletion-protection",
        "--multi-az" if db["standby"] else "--no-multi-az", bills=bills).get("DBInstance")
    c.info("         its password is made and kept by the cloud, in its secret store   [bills while idle: one stored secret]")


def drift(c, want, have):
    """Say where a database that already exists differs. Nothing here is
    changed by the pack: each is a change to production data's home."""
    if have.get("PubliclyAccessible"):
        c.note("DANGER: the database can be given a public address. Turn that off: it is one setting, changed in place.")
    if not have.get("StorageEncrypted"):
        c.note("The database is not encrypted, and that cannot be switched on: it takes a copy into a new, "
               "encrypted database and a swap (rules.md, \"Encryption\").")
    if not have.get("DeletionProtection") and want["deletion_protection"]:
        c.note("The database is not protected from deletion, and the configuration says it should be.")
    if have.get("BackupRetentionPeriod") != want["keeps_days"]:
        c.note("The database keeps %s days of backups; the configuration says %d."
               % (have.get("BackupRetentionPeriod"), want["keeps_days"]))
    if bool(have.get("MultiAZ")) != want["standby"]:
        c.note("The database's standby is %s; the configuration says %s."
               % ("on" if have.get("MultiAZ") else "off", "on" if want["standby"] else "off"))


def cache(c, cfg, s, n):
    want, name = cfg["cache"], n.of("cache")
    if c.look("elasticache", "describe-cache-subnet-groups", "--cache-subnet-group-name", name,
              missing=("CacheSubnetGroupNotFoundFault",)) is None:
        c.change("create", "the cache's place in the private subnets", "elasticache", "create-cache-subnet-group",
                 "--cache-subnet-group-name", name, "--cache-subnet-group-description", "%s cache" % n.base,
                 "--subnet-ids", *s["private_subnets"])
    found = c.look("elasticache", "describe-cache-clusters", "--cache-cluster-id", name, "--show-cache-node-info",
                   missing=("CacheClusterNotFound",))
    if found is not None:
        s["cache"] = found["CacheClusters"][0]
        return
    c.change("create", "cache %s (one node, %s)" % (name, want["size"]), "elasticache", "create-cache-cluster",
             "--cache-cluster-id", name, "--engine", "redis", "--engine-version", want["engine_version"],
             "--cache-node-type", want["size"], "--num-cache-nodes", 1, "--cache-subnet-group-name", name,
             "--security-group-ids", s["groups"]["cache"], bills="by the hour")
    s["cache"] = Pending("<the cache>")


def database_ready(c, cfg, s, n):
    """Wait for the database, then note where it is and where its password is kept."""
    name = n.of("db")
    if (s["database"] or {}).get("DBInstanceStatus") != "available":
        if c.wait("until the database is ready (minutes)", "rds", "wait", "db-instance-available",
                  "--db-instance-identifier", name):
            s["database"] = c.look("rds", "describe-db-instances", "--db-instance-identifier", name)["DBInstances"][0]
    db = s["database"]
    if pending(db) or not db.get("Endpoint"):
        s["database_facts"] = {k: Pending("<the database's %s>" % k) for k in ("host", "port", "password_secret")}
    else:
        s["database_facts"] = {"host": db["Endpoint"]["Address"], "port": str(db["Endpoint"]["Port"]),
                               "password_secret": (db.get("MasterUserSecret") or {}).get("SecretArn")}
        if not s["database_facts"]["password_secret"]:
            c.note("This database's password is not kept by the cloud's secret store: it was made another way. "
                   "The pack does not handle it; put it in the settings store yourself.")
    s["database_facts"].update(name=cfg["database"]["name"], user=cfg["database"]["user"])


def cache_ready(c, cfg, s, n):
    name = n.of("cache")
    if pending(s["cache"]) or s["cache"].get("CacheClusterStatus") != "available":
        if c.wait("until the cache is ready (minutes)", "elasticache", "wait", "cache-cluster-available",
                  "--cache-cluster-id", name):
            s["cache"] = c.look("elasticache", "describe-cache-clusters", "--cache-cluster-id", name,
                                "--show-cache-node-info")["CacheClusters"][0]
    nodes = [] if pending(s["cache"]) else s["cache"].get("CacheNodes") or []
    if nodes:
        s["cache_facts"] = {"host": nodes[0]["Endpoint"]["Address"], "port": str(nodes[0]["Endpoint"]["Port"])}
    else:
        s["cache_facts"] = {"host": Pending("<the cache's address>"), "port": Pending("<the cache's port>")}


# --- file storage ---

def store(c, cfg, s, n, spec, extra_policy=()):
    """One store of files: private, encrypted, refusing unencrypted traffic.
    Its settings are put again on every run: a store whose settings failed
    half way would otherwise say "already exists" for ever and stay wrong."""
    name = n.bucket(spec["name"])
    try:
        exists = c.look("s3api", "head-bucket", "--bucket", name, missing=("404",)) is not None
    except CloudError as e:
        if e.code == "403":
            # Store names are shared with every customer of the cloud.
            raise Refused("a store called %s exists and this access may not use it: most likely it is "
                          "someone else's" % name)
        raise
    if not exists:
        create = ("s3api", "create-bucket", "--bucket", name)
        try:
            c.change("create", "file store %s" % name, *create, "--create-bucket-configuration",
                     "LocationConstraint=%s" % cfg["region"], bills="only by what is stored in it")
        except CloudError as e:
            # The cloud's oldest region refuses to be named here; everywhere else must be.
            if e.code != "InvalidLocationConstraint":
                raise
            c.again(*create)
    c.change("ensure", "%s: no public access of any kind" % name, "s3api", "put-public-access-block", "--bucket", name,
             "--public-access-block-configuration",
             "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true")
    c.change("ensure", "%s: encrypted at rest" % name, "s3api", "put-bucket-encryption", "--bucket", name,
             "--server-side-encryption-configuration",
             j({"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}))
    bucket = "arn:aws:s3:::%s" % name
    policy = [{"Sid": "EncryptedTrafficOnly", "Effect": "Deny", "Principal": "*", "Action": "s3:*",
               "Resource": [bucket, bucket + "/*"], "Condition": {"Bool": {"aws:SecureTransport": "false"}}}]
    c.change("ensure", "%s: refuses unencrypted traffic" % name, "s3api", "put-bucket-policy", "--bucket", name,
             "--policy", j({"Version": "2012-10-17", "Statement": policy + list(extra_policy)}))
    rules = [{"ID": "unfinished-uploads", "Status": "Enabled", "Filter": {"Prefix": ""},
              "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7}}]
    if spec.get("expire_days"):
        rules.append({"ID": "expire", "Status": "Enabled", "Filter": {"Prefix": ""},
                      "Expiration": {"Days": spec["expire_days"]}})
    # This call replaces the store's whole set of rules: these are the only ones it will have.
    c.change("ensure", "%s: %s" % (name, "files deleted after %d days" % spec["expire_days"] if spec.get("expire_days")
                                   else "files kept; unfinished uploads cleared"),
             "s3api", "put-bucket-lifecycle-configuration", "--bucket", name,
             "--lifecycle-configuration", j({"Rules": rules}))
    if spec.get("browser_uploads_from"):
        cors = {"CORSRules": [{"AllowedOrigins": spec["browser_uploads_from"], "AllowedMethods": ["PUT", "GET"],
                               "AllowedHeaders": ["content-type"], "ExposeHeaders": ["ETag"], "MaxAgeSeconds": 3000}]}
        c.change("ensure", "%s: browsers at %s may upload straight to it" % (name, ", ".join(spec["browser_uploads_from"])),
                 "s3api", "put-bucket-cors", "--bucket", name, "--cors-configuration", j(cors))
    return name


def storage(c, cfg, s, n):
    s["stores"] = {spec["name"]: store(c, cfg, s, n, spec) for spec in cfg.get("storage", [])}
    mail = cfg.get("email_in")
    if mail:
        # Mail from strangers: only the mail service may write, only from this
        # account, only under one prefix, and nothing is kept for long.
        name = n.bucket("mail-in")
        s["mail_store"] = store(c, cfg, s, n, {"name": "mail-in", "expire_days": mail["keep_days"]}, extra_policy=[{
            "Sid": "MailServiceWritesFromThisAccount", "Effect": "Allow", "Principal": {"Service": "ses.amazonaws.com"},
            "Action": "s3:PutObject", "Resource": "arn:aws:s3:::%s/%s*" % (name, MAIL_PREFIX),
            "Condition": {"StringEquals": {"aws:SourceAccount": s["account"]}}}])


MAIL_PREFIX = "mail/"


# --- logs ---

def log_group(c, name, days):
    """A place for logs with an end date. Made before anything writes to it:
    a log group the cloud makes by itself keeps everything for ever."""
    found = c.look("logs", "describe-log-groups", "--log-group-name-prefix", name)
    have = [g for g in (found or {}).get("logGroups", []) if g["logGroupName"] == name]
    if not have:
        c.change("create", "logs %s" % name, "logs", "create-log-group", "--log-group-name", name,
                 bills="by what is written and kept")
    if not have or have[0].get("retentionInDays") != days:
        c.change("change" if have else "ensure", "%s: kept %d days" % (name, days), "logs", "put-retention-policy",
                 "--log-group-name", name, "--retention-in-days", days)


def logs(c, cfg, s, n):
    days = cfg["logs"]["keep_days"]
    for svc in cfg.get("services", []):
        log_group(c, n.log_group(svc["name"]), days)
    for fn in cfg.get("functions", []):
        log_group(c, n.function_log_group(fn["name"]), days)


# --- the settings store ---

def write_settings(c, cfg, s, n):
    """Fill in the plain settings the pack knows because it made the thing.
    Never a secret: those are typed in by the user, straight into the store."""
    facts = {}
    for key, value in (s.get("database_facts") or {}).items():
        facts["database." + key] = value
    for key, value in (s.get("cache_facts") or {}).items():
        facts["cache." + key] = value
    for name, bucket in s.get("stores", {}).items():
        facts["storage." + name] = bucket
    if cfg.get("email_out"):
        facts["email_out.from"] = cfg["email_out"]["from"]
    if cfg.get("email_in") and s.get("mail_ready"):
        # Written last and only when mail can really arrive: an app that sees
        # the address shows it to customers.
        facts["email_in.domain"] = cfg["email_in"]["domain"]
    for name, source in sorted(cfg["settings"]["write"].items()):
        value = facts.get(source)
        if value is None:
            c.wait_for("the setting %s, until %s is known" % (name, source))
            continue
        path = n.setting(name)
        have = None if pending(value) else c.look("ssm", "get-parameter", "--name", path, missing=("ParameterNotFound",))
        if have and have["Parameter"]["Value"] == value:
            continue
        c.change("change" if have else "create", "setting %s = %s" % (name, value), "ssm", "put-parameter",
                 "--name", path, "--type", "String", "--value", value, "--overwrite")


def missing_settings(c, cfg, n, names):
    """Which of these settings are not in the store. Names only: a value is
    never read, so a secret can never be printed."""
    names, have = sorted(set(names)), set()
    for at in range(0, len(names), 10):
        found = c.look("ssm", "describe-parameters", "--parameter-filters",
                       "Key=Name,Option=Equals,Values=%s" % ",".join(n.setting(x) for x in names[at:at + 10]))
        if found is None:
            return None
        have |= {p["Name"] for p in found.get("Parameters", [])}
    return [x for x in names if n.setting(x) not in have]
