"""setup: the part of setting a project up that a program can do.

The setup playbook (playbooks/setup) reads a project and proposes its
profile. Most of that is judgement. Two things in it must come out the same
every time, and they are here:

  setup read          before the project has a profile: every answer a program
                      can read without judgement (from git, from the code host,
                      from this machine), each with where it was read; the
                      answers Zuuba proposes when a project has no reason to
                      differ; and where Zuuba's own files for setup are
  setup check [FILE]  is the proposed profile a valid one? When it is, the file
                      is put in the layout the engine itself writes, so the
                      first change the engine saves later is not a reformat.
                      It also lists every file or playbook the profile points
                      at that is not in the tree. Exit 3 when it is not valid.

Neither needs a profile or a machine file, and neither changes anything but
the one file `check` is given. Nothing is in force until that file is on the
project's main branch (profilestore.py).
"""

import json
import os
import re
import socket

import codehost
import profilestore
import review
import stages
from base import fail, out, sh
from context import load_driver, primary_checkout, shipped
from profilestore import ROOT, profile_check

# Where the machine keeps the name of its own time zone.
ZONE_LINK = "/etc/localtime"
# Settings that name a place things are written to later (Zuuba's own batch
# tree, the folders its playbooks write documents into), so nothing need be
# there beforehand.
WRITTEN_LATER = ("code_home.merge.batch_worktree", "code_home.documents.specs", "code_home.documents.plans",
                 "code_home.documents.sign_offs", "code_home.documents.ux_reviews",
                 "code_home.documents.mockups", "code_home.documents.announcements", "rulebooks.decisions")


def short(name):
    """A name made machine-safe, the way the profile wants a short name."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or None


def local_zone():
    """This machine's time zone as an IANA name; None when it does not say."""
    m = re.search(r"/zoneinfo/(.+)$", os.path.realpath(ZONE_LINK))
    name = m.group(1) if m else None
    return name if name and profile_check.known_timezone(name) is not False else None


def count(checkout, *args):
    p = sh(["git", "-C", checkout] + list(args), check=False)
    return p.stdout.strip() if p.returncode == 0 else None


# --- read ---------------------------------------------------------------------------

def read(args):
    checkout = os.path.realpath(args.checkout) if args.checkout else primary_checkout(os.getcwd())
    if not checkout:
        fail("run this inside the project's checkout", 2)
    found, hints = [], []

    def note(setting, value, source):
        found.append({"setting": setting, "value": value, "from": source})

    # The code home: from git, then from the code host.
    where = codehost.origin(checkout)
    repository = where and where["repository"]
    if repository:
        note("code_home.host", where["host"], "git: the address of origin")
        note("code_home.repository", repository, "git: the address of origin")
    elif where:
        hints.append({"setting": "code_home.repository", "hint": "origin is %s, which is not on a code host Zuuba "
                                                                 "works with" % where["address"]})
    else:
        hints.append({"setting": "code_home.repository", "hint": "the checkout has no origin yet"})
    name = repository.split("/", 1)[1] if repository else os.path.basename(checkout)
    note("project.name", name, "the repository's name: ask what people call the product")
    note("project.slug", short(name), "the repository's name, made machine-safe")
    branch = profilestore.default_branch(checkout)
    if branch:
        note("code_home.main_branch", branch, "git: what origin calls its default branch")
    host = None
    if repository:
        try:
            host = codehost.about(checkout, repository)
        except RuntimeError as e:
            hints.append({"setting": "code_home.merge", "hint": "the code host could not be asked how changes merge "
                                                                "there: %s" % e})
    if host:
        if not branch and host["main_branch"]:
            branch = host["main_branch"]
            note("code_home.main_branch", branch, "the code host: the repository's default branch")
        methods = host["merge_methods"]
        if methods and len(methods) == 1:
            note("code_home.merge.method", methods[0], "the code host: the only way it lets a change merge")
        elif methods:
            hints.append({"setting": "code_home.merge.method", "hint": "the code host allows %s: read how the last "
                                                                       "changes landed, or ask" % ", ".join(methods)})
        else:
            hints.append({"setting": "code_home.merge.method", "hint": "the code host shows how changes may merge "
                                                                       "only to an account that can write to the "
                                                                       "repository"})
        if host["delete_branch"] is not None:
            note("code_home.merge.delete_branch", bool(host["delete_branch"]),
                 "the code host: whether it deletes a branch when its change merges")
    if not branch:
        branch = count(checkout, "rev-parse", "--abbrev-ref", "HEAD")
        if branch and branch != "HEAD":
            note("code_home.main_branch", branch, "git: the branch checked out here (origin names no default): confirm")

    # This machine.
    zone = local_zone()
    if zone:
        note("reach.timezone", zone, "this machine's own clock: ask whether it is the user's zone")
    kind = next((k for k in shipped("machine") if load_driver(k, "machine").this_machine()), None)
    here = short(socket.gethostname().split(".")[0])
    if kind and here:
        note("machines.list.name", here, "this machine's own name: any short name will do")
        note("machines.list.type", kind, "the kind of machine this was run on")
        note("machines.in_charge", here, "the machine this was run on: ask whether another should run the manager")
    elif not kind:
        hints.append({"setting": "machines.list.type", "hint": "Zuuba has no driver for this kind of machine (it "
                                                               "ships: %s)" % ", ".join(shipped("machine"))})

    # The AI tool: the drivers Zuuba ships, and what each proposes.
    tools = {}
    for tool in shipped("ai_tool"):
        driver = load_driver(tool, "ai_tool")
        tools[tool] = {"jobs": getattr(driver, "DEFAULT_JOBS", None),
                       # The names a user may change a job's model and effort to.
                       "models": list(getattr(driver, "MODELS", ())),
                       "efforts": list(getattr(driver, "EFFORTS", ())),
                       "reads_first": list(getattr(driver, "INSTRUCTION_FILES", ()))}
    tool = args.tool
    tool_source = "--tool" if args.tool else "the one AI tool Zuuba ships a driver for"
    if not tool:
        if len(tools) == 1:
            tool = next(iter(tools))
        else:
            installed = [t for t in tools if (load_driver(t, "ai_tool").ready() or [{}])[0].get("state") == "ok"]
            if len(installed) == 1:
                tool = installed[0]
                tool_source = "the one AI tool installed and signed in on this machine"
    if tool and tool not in tools:
        fail("Zuuba has no driver for an AI tool named %s (it ships: %s)" % (tool, ", ".join(tools)), 2)
    if tool:
        note("ai_tool.driver", tool, tool_source)
        if tools[tool]["jobs"]:
            note("ai_tool.jobs", tools[tool]["jobs"], "the models and efforts this tool's driver proposes: the ones Zuuba was built with")
        first = next((f for f in tools[tool]["reads_first"] if os.path.isfile(os.path.join(checkout, f))), None)
        if first:
            note("rulebooks.project_instructions", first, "the file this AI tool reads first in a project, found in the checkout")
        else:
            hints.append({"setting": "rulebooks.project_instructions",
                          "hint": "the checkout has none of the files this AI tool reads first (%s)"
                                  % ", ".join(tools[tool]["reads_first"])})
    else:
        hints.append({"setting": "ai_tool.driver", "hint": "ask which AI tool the project uses: %s" % ", ".join(tools)})

    # Is this a project that is already running?
    tip = next((r for r in ("refs/remotes/origin/%s" % branch, "refs/heads/%s" % branch, "HEAD")
                if branch and count(checkout, "rev-parse", "--verify", "-q", r + "^{commit}")), None)
    files = (count(checkout, "ls-tree", "-r", "--name-only", tip) or "").splitlines() if tip else []
    try:
        _profile, source, _problem = profilestore.in_force(checkout)
    except RuntimeError as e:
        source = None if str(e).startswith("no profile") else "not valid"
    with open(os.path.join(ROOT, "profile", "defaults.json"), encoding="utf-8") as fh:
        defaults = json.load(fh)
    out({"ok": True, "checkout": checkout,
         "project": {"commits": int(count(checkout, "rev-list", "--count", tip) or 0) if tip else 0,
                     "files": len(files), "read_from": tip,
                     # None: no profile yet. Otherwise where the one in force is, or "not valid".
                     "profile": source},
         "found": found, "hints": hints,
         "ai_tools": tools,
         # What Zuuba proposes where a project has no reason to differ. Not a whole profile.
         "defaults": defaults,
         "zuuba": {"format": os.path.join(ROOT, "profile", "schema.json"),
                   "defaults": os.path.join(ROOT, "profile", "defaults.json"),
                   "example": os.path.join(ROOT, "profile", "example.json"),
                   "checker": os.path.join(ROOT, "profile", "check.py"),
                   "playbook": os.path.join(ROOT, "playbooks", "setup")}})


# --- check --------------------------------------------------------------------------

def pointers(value, node, root, where, found):
    """Every answer in `value` that names a file, a folder or a playbook:
    (setting, kind, what it names)."""
    kind = node["$ref"].rsplit("/", 1)[-1] if "$ref" in node else None
    if kind in ("path", "rulebook", "playbook") and isinstance(value, str):
        found.append((where, kind, value))
        return
    node = profile_check.resolve(node, root) or node
    if isinstance(value, dict):
        extra = node.get("additionalProperties")
        for key, sub in value.items():
            child = node.get("properties", {}).get(key) or (extra if isinstance(extra, dict) else None)
            if child:
                pointers(sub, child, root, "%s.%s" % (where, key) if where else key, found)
    elif isinstance(value, list) and isinstance(node.get("items"), dict):
        for i, item in enumerate(value):
            pointers(item, node["items"], root, "%s[%d]" % (where, i), found)


def not_in_tree(profile, tree):
    """What the profile points at that the tree does not hold."""
    with open(profile_check.PROFILE_SCHEMA, encoding="utf-8") as fh:
        schema = json.load(fh)
    found, missing = [], []
    pointers(profile, schema, schema, "", found)
    for setting, kind, value in found:
        if setting in WRITTEN_LATER or (kind == "rulebook" and value == "default"):
            continue
        path = os.path.join(tree, value)
        there = os.path.exists(path)
        if kind == "playbook":
            there = there or os.path.isfile(os.path.join(ROOT, "playbooks", value, "SKILL.md"))
        if not there:
            missing.append({"setting": setting, "names": value})
    return missing


def check(args):
    tree = review.toplevel(os.getcwd())
    path = os.path.realpath(args.file) if args.file else (tree and os.path.join(tree, profilestore.PATH))
    if not path:
        fail("name the proposed profile, or run this inside the tree that holds it", 2)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        fail("%s cannot be read (%s)" % (path, e.strerror or e), 2)
    base = {"ok": True, "file": path, "rewritten": False,
            "in_force": False, "note": "nothing is in force until this file is on the project's main branch"}
    try:
        data = profile_check.parse_json(text, path)
        errors = profile_check.check_profile(data)
    except profile_check.Unreadable as e:
        data = None
        errors = [str(e)]
    if not errors and data is not None:
        for where, stage in stages.iter_stages(data["ai_tool"].get("stages")):
            errors.extend("ai_tool.stages." + p for p in stages.stage_problems(where, stage))
    if errors:
        out(dict(base, valid=False, errors=errors))
        raise SystemExit(review.REFUSED)
    layout = profilestore.canonical(data)
    if layout != text:
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(layout)
        os.replace(tmp, path)
    home = review.toplevel(os.path.dirname(path)) or tree
    out(dict(base, valid=True, errors=[], rewritten=layout != text,
             not_in_tree=not_in_tree(data, home) if home else []))


def cmd_setup(args):
    (read if args.action == "read" else check)(args)
