"""config: the pack's own configuration file, one per environment.

Everything that is true of one project is here and nowhere in the pack's code:
its name, region, domain, sizes and counts. FIELDS is the one list of what the
file may hold; README.md explains each field and a test keeps the two in step.
The file holds no account number and no secret: the account is named on the
command line when changes are made, and secrets go straight into the cloud's
own store.

Standard library only; runs on Python 3.9.
"""

import json
import math
import re

VERSION = 1
SHORT = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SETTING = re.compile(r"^[A-Z][A-Z0-9_]*$")
# The retention periods the log service accepts, in days.
LOG_DAYS = (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653)
EXITS = ("none", "gateway", "instance")
# What the pack can write into the settings store by itself, because it made the thing.
WRITABLE = ("database.host", "database.port", "database.name", "database.user", "database.password_secret",
            "cache.host", "cache.port", "email_out.from", "email_in.domain")

# (field, type, needed, meaning). "[]" marks a list; each entry has the fields under it.
FIELDS = [
    ("config_version", int, True, "The version of this format. Always 1."),
    ("project", str, True, "The project's short name. Every name in the cloud starts with it."),
    ("environment", str, True, "Which copy of the system this file describes: production, test. It follows the project in every name."),
    ("region", str, True, "The region everything is made in."),
    ("settings.required", list, True, "Names of settings only you can supply, mostly secrets. The pack never sets them; it checks they exist."),
    ("settings.write", dict, True, "Settings the pack fills in itself, as the app's name for it and what goes in."),
    ("domain.zone", str, False, "The domain whose records the cloud keeps. The zone must already exist."),
    ("domain.certificate_name", str, False, "The name on the certificate, for example a star and the domain."),
    ("network.public_zones", list, True, "Two zones of the region. The load balancer and the containers run in them."),
    ("network.private_subnets[].zone", str, True, "The zone of one private part of the network."),
    ("network.private_subnets[].cidr", str, True, "Its range of addresses, free inside the account's default network."),
    ("network.exit", str, True, "How private parts call out: none, gateway (the cloud runs it) or instance (one small machine)."),
    ("network.exit_size", str, False, "The size of that machine. Needed when exit is instance."),
    ("database.engine_version", str, False, "The PostgreSQL version."),
    ("database.size", str, False, "The size of the database's machine."),
    ("database.storage_gb", int, False, "Disk for the database, in gigabytes."),
    ("database.name", str, False, "The name of the first database inside it."),
    ("database.user", str, False, "The name of its owner account. The password is made and kept by the cloud."),
    ("database.keeps_days", int, False, "How many days back the data can be brought back to."),
    ("database.standby", bool, False, "Whether a second copy stands by in another zone. It about doubles the price."),
    ("database.deletion_protection", bool, False, "Whether one command can delete it. Leave true outside a scratch environment."),
    ("database.max_connections", int, False, "How many connections this size of database takes."),
    ("database.reserved_connections", int, False, "How many of those the database keeps for itself and for you."),
    ("database.operator_door", bool, False, "Whether a small machine with no way in from the internet is kept for reaching the database by hand."),
    ("database.door_size", str, False, "The size of that machine. Needed with operator_door."),
    ("cache.size", str, False, "The size of the cache. Leave the whole section out to have no cache."),
    ("cache.engine_version", str, False, "The cache's version."),
    ("storage[].name", str, True, "A short name for one store of files."),
    ("storage[].expire_days", int, False, "Delete files older than this. Left out, files are kept."),
    ("storage[].browser_uploads_from", list, False, "The web addresses a browser may upload from, straight to the store."),
    ("logs.keep_days", int, True, "How long logs are kept."),
    ("load_balancer.idle_seconds", int, False, "How long an idle connection is held."),
    ("containers.architecture", str, False, "The kind of processor the containers are built for: ARM64 or X86_64."),
    ("containers.spare_capacity", bool, False, "Whether copies beyond the first run on capacity the cloud may take back."),
    ("services[].name", str, True, "A short name for one container service: api, web."),
    ("services[].host", str, True, "The name it answers on. A website is a service like any other."),
    ("services[].port", int, True, "The port its container listens on."),
    ("services[].health_path", str, True, "The path that answers when the service is well, without asking the database."),
    ("services[].cpu", int, True, "Processor for one copy, in the cloud's units."),
    ("services[].memory", int, True, "Memory for one copy, in megabytes."),
    ("services[].copies", int, True, "How many copies run."),
    ("services[].max_percent_during_release", int, True, "How many copies may run during a release, as a share of copies."),
    ("services[].database_pool", int, False, "The most database connections one copy holds. Left out, it holds none."),
    ("services[].sticky", bool, False, "Whether a visitor keeps reaching the same copy."),
    ("services[].settings", list, False, "Settings handed to the container as it starts. A copy cannot start while one is missing."),
    ("services[].storage", list, False, "The stores of files it may read and write."),
    ("services[].environment", dict, False, "Plain values for the container. Never a secret."),
    ("services[].keep_images", int, True, "How many built images are kept."),
    ("functions[].name", str, True, "A short name for one function."),
    ("functions[].runtime", str, True, "The language runtime it runs on."),
    ("functions[].handler", str, True, "Where in its code it starts."),
    ("functions[].timeout_seconds", int, True, "The longest one run may take."),
    ("functions[].memory_mb", int, True, "Memory for one run."),
    ("functions[].reaches_database", bool, True, "Whether it opens a database connection. If so it runs inside the private network."),
    ("functions[].at_once", int, False, "The most runs at the same moment. Needed for one that reaches the database."),
    ("functions[].schedule", str, False, "When it runs by itself, as a rate or a cron expression."),
    ("functions[].storage", list, False, "The stores of files it may read and write."),
    ("email_out.from", str, False, "The address the product's own mail comes from."),
    ("email_in.domain", str, False, "A sub-domain of its own that receives mail for the product."),
    ("email_in.function", str, False, "The function handed each message."),
    ("email_in.keep_days", int, False, "How long received mail is kept."),
    ("deploy.repository", str, False, "The repository releases start from, as owner and name."),
    ("deploy.branch", str, False, "The only branch that may release."),
    ("deploy.subject", str, False, "Only for a repository the code host names with numbers: the whole name it signs in under."),
]

# The fields that hold a list of entries.
LISTS = {name.split("[]")[0] for name, _kind, _needed, _why in FIELDS if "[]" in name}

SECTIONS_ALL_OR_NONE = {
    "domain": ("zone", "certificate_name"),
    "database": ("engine_version", "size", "storage_gb", "name", "user", "keeps_days", "standby",
                 "deletion_protection", "max_connections", "reserved_connections", "operator_door"),
    "cache": ("size", "engine_version"),
    "email_in": ("domain", "function", "keep_days"),
    "deploy": ("repository", "branch"),
    "containers": ("architecture", "spare_capacity"),
    "load_balancer": ("idle_seconds",),
}


def load(path):
    with open(path) as fh:
        cfg = json.load(fh)
    problems = check(cfg)
    if problems:
        raise ValueError("%s is not a valid configuration:\n  - %s" % (path, "\n  - ".join(problems)))
    return cfg


def _known():
    """{dotted path with [] marks: (type, needed)}"""
    return {name: (kind, needed) for name, kind, needed, _why in FIELDS}


def _walk(node, prefix, problems, known):
    for key, value in node.items():
        here = prefix + key
        if isinstance(value, list) and here in LISTS:
            for n, entry in enumerate(value):
                if not isinstance(entry, dict):
                    problems.append("%s: entry %d must be a set of fields" % (here, n + 1))
                    continue
                _walk(entry, here + "[].", problems, known)
                for name, (_kind, needed) in known.items():
                    if name.startswith(here + "[].") and needed and name[len(here) + 3:] not in entry:
                        problems.append("%s: entry %d has no %s" % (here, n + 1, name[len(here) + 3:]))
        elif here in known:
            kind = known[here][0]
            ok = isinstance(value, kind) and not (kind is int and isinstance(value, bool))
            if not ok:
                problems.append("%s must be %s" % (here, {str: "text", int: "a whole number", bool: "true or false",
                                                          list: "a list", dict: "a set of names and values"}[kind]))
        elif isinstance(value, dict) and any(k.startswith(here + ".") for k in known):
            _walk(value, here + ".", problems, known)
        else:
            # A misspelt field that is silently ignored would leave a default nobody chose.
            problems.append("%s is not a field this format has" % here)


def check(cfg):
    """Every reason this file cannot be used, in plain words. Empty when it can."""
    problems, known = [], _known()
    if not isinstance(cfg, dict):
        return ["the file must hold one set of fields"]
    _walk(cfg, "", problems, known)
    for name, (_kind, needed) in known.items():
        if needed and "[]" not in name and get(cfg, name) is None:
            problems.append("%s is missing" % name)
    if problems:
        return problems
    if cfg["config_version"] != VERSION:
        problems.append("config_version must be %d" % VERSION)
    for name in ("project", "environment"):
        if not SHORT.match(cfg[name]):
            problems.append("%s must be lowercase letters, digits and dashes" % name)
    for section, fields in SECTIONS_ALL_OR_NONE.items():
        if section in cfg:
            for field in fields:
                if field not in cfg[section]:
                    problems.append("%s.%s is missing" % (section, field))
    base = "%s-%s" % (cfg["project"], cfg["environment"])
    net = cfg["network"]
    if net["exit"] not in EXITS:
        problems.append("network.exit must be one of: %s" % ", ".join(EXITS))
    if net["exit"] == "instance" and not net.get("exit_size"):
        problems.append("network.exit_size is needed when exit is instance")
    if len(set(net["public_zones"])) != 2:
        problems.append("network.public_zones must name exactly two different zones: the load balancer needs two, "
                        "and each one more is one more public address billed by the hour")
    zones = {s["zone"] for s in net["private_subnets"]}
    private_users = bool(cfg.get("database") or cfg.get("cache")
                         or any(f["reaches_database"] for f in cfg.get("functions", [])))
    if private_users and len(zones) < 2:
        problems.append("network.private_subnets must cover two zones: a managed database refuses fewer")
    db = cfg.get("database")
    if db:
        if db["operator_door"] and net["exit"] == "none":
            problems.append("database.operator_door needs network.exit: the door is reached through the cloud's own "
                            "session service, which the machine must be able to call")
        if db["operator_door"] and not db.get("door_size"):
            problems.append("database.door_size is needed with operator_door")
        if db["keeps_days"] < 1:
            problems.append("database.keeps_days must be at least 1: zero switches backups off")
    if cfg["logs"]["keep_days"] not in LOG_DAYS:
        problems.append("logs.keep_days must be one of: %s" % ", ".join(str(d) for d in LOG_DAYS))
    stores = [s["name"] for s in cfg.get("storage", [])]
    settings = set(cfg["settings"]["required"]) | set(cfg["settings"]["write"])
    for name in settings:
        if not SETTING.match(name):
            problems.append("settings: %s must be capital letters, digits and underscores" % name)
    for name, source in cfg["settings"]["write"].items():
        if source not in WRITABLE and not (source.startswith("storage.") and source[8:] in stores):
            problems.append("settings.write: %s asks for %s, which the pack cannot fill in" % (name, source))
        elif source.split(".")[0] in ("database", "cache", "email_in", "email_out") and source.split(".")[0] not in cfg:
            problems.append("settings.write: %s asks for %s, and there is no %s section" % (name, source, source.split(".")[0]))
    seen = set()
    for kind in ("services", "functions", "storage"):
        for entry in cfg.get(kind, []):
            name = entry["name"]
            if not SHORT.match(name):
                problems.append("%s: %s must be lowercase letters, digits and dashes" % (kind, name))
            if (kind, name) in seen:
                problems.append("%s: %s is there twice" % (kind, name))
            seen.add((kind, name))
            for store in entry.get("storage", []) if kind != "storage" else []:
                if store not in stores:
                    problems.append("%s %s: there is no store of files called %s" % (kind, name, store))
    for svc in cfg.get("services", []):
        # A load balancer's target group takes a name of at most 32 characters.
        if len("%s-%s" % (base, svc["name"])) > 32:
            problems.append("services: %s-%s is longer than 32 characters, the most a load balancer's target takes"
                            % (base, svc["name"]))
        for name in svc.get("settings", []):
            if name not in settings:
                problems.append("services %s: the setting %s is in neither settings.required nor settings.write"
                                % (svc["name"], name))
        if svc["max_percent_during_release"] < 100 + math.ceil(100.0 / svc["copies"]):
            problems.append("services %s: max_percent_during_release leaves no room to start a new copy beside the old ones"
                            % svc["name"])
    if cfg.get("services"):
        for section in ("domain", "containers", "load_balancer"):
            if section not in cfg:
                problems.append("services need a %s section" % section)
        if len(base + "-lb") > 32:
            problems.append("%s-lb is longer than 32 characters, the most a load balancer's name takes" % base)
    for fn in cfg.get("functions", []):
        if fn["reaches_database"] and not fn.get("at_once"):
            problems.append("functions %s: at_once is needed for a function that reaches the database, "
                            "or its runs can use up every connection" % fn["name"])
        m = re.match(r"^rate\((\d+) (\w+)\)$", fn.get("schedule") or "")
        if m and (m.group(1) == "1") == m.group(2).endswith("s"):
            problems.append("functions %s: a rate of 1 takes the unit without an s, and any other number with it"
                            % fn["name"])
    mail = cfg.get("email_in")
    if mail:
        zone = (cfg.get("domain") or {}).get("zone", "")
        # The main domain's mail records are what people's own mailboxes hang on.
        if not zone or not mail["domain"].endswith("." + zone):
            problems.append("email_in.domain must be a sub-domain of domain.zone, never the domain itself")
        if mail["function"] not in [f["name"] for f in cfg.get("functions", [])]:
            problems.append("email_in.function names no function in this file")
    used, limit, sums = connections(cfg)
    if db and used > limit:
        problems.append("the database takes %d connections and this file can open %d (%s): lower a pool, the copies, "
                        "max_percent_during_release or at_once, or choose a larger database" % (limit, used, sums))
    return problems


def connections(cfg):
    """(the most connections this configuration can open, what the database
    has to give, the sum in words). The worst moment is a release: old and new
    copies of a service run side by side, and each holds its whole pool."""
    db = cfg.get("database")
    if not db:
        return 0, 0, ""
    parts, total = [], 0
    for svc in cfg.get("services", []):
        pool = svc.get("database_pool", 0)
        if pool:
            peak = int(math.floor(svc["copies"] * svc["max_percent_during_release"] / 100.0))
            parts.append("%s %d copies during a release x %d" % (svc["name"], peak, pool))
            total += peak * pool
    for fn in cfg.get("functions", []):
        if fn["reaches_database"]:
            parts.append("%s %d at once" % (fn["name"], fn.get("at_once", 0)))
            total += fn.get("at_once", 0)
    return total, db["max_connections"] - db["reserved_connections"], "; ".join(parts)


def get(cfg, dotted):
    node = cfg
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


class Names:
    """Every name the pack gives a thing. One place, so setup, teardown and the
    record always agree."""

    def __init__(self, cfg, account):
        self.project, self.environment, self.account = cfg["project"], cfg["environment"], account
        self.base = "%s-%s" % (self.project, self.environment)
        self.region = cfg["region"]

    def of(self, what):
        return "%s-%s" % (self.base, what)

    def bucket(self, name):
        # A store's name is shared with every customer of the cloud, so the account goes in it.
        return "%s-%s-%s-%s" % (self.project, name, self.account, self.environment)

    def setting(self, name):
        return "/%s/%s/%s" % (self.project, self.environment, name)

    def settings_path(self):
        return "parameter/%s/%s/*" % (self.project, self.environment)

    def log_group(self, name):
        return "/%s/%s/%s" % (self.project, self.environment, name)

    def function_log_group(self, name):
        return "/aws/lambda/%s" % self.of(name)

    def repository(self, service):
        return self.of(service)

    def arn(self, service, rest, region=True):
        return "arn:%s:%s:%s:%s:%s" % ("aws", service, self.region if region else "", self.account, rest)
