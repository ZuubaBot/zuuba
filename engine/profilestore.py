"""profilestore: the profile in force, and how a change to it is saved.

The profile in force is the copy on the project's main branch, as this machine
last fetched it. Every machine therefore reads the same answers whatever its
checkout has open, and a change takes effect when it lands, like any other
change. Before the profile has ever been committed (a project being set up) the
copy in the checkout is used.

A copy that is not valid is never used. The last valid copy, kept in Zuuba's
state folder, stays in force and every answer carries a warning, so a slip in
the profile cannot stop the watcher that keeps the manager alive.

A change the user orders (a new daily budget) is committed straight onto the
main branch, with no working tree touched: nothing a person or a worker has
open is disturbed.
"""

import json
import os
import subprocess
import sys

from base import read_json, sh, write_json
import refs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "profile"))
import check as profile_check  # noqa: E402

PATH = ".zuuba/profile.json"
DELETE = object()


def _parse(text, label):
    """(data, errors): errors is empty only for a whole, valid profile."""
    try:
        data = profile_check.parse_json(text, label)
    except profile_check.Unreadable as e:
        return None, [str(e)]
    return data, profile_check.check_profile(data)


def _main_branch(*copies):
    for data in copies:
        try:
            branch = data["code_home"]["main_branch"]
        except (KeyError, TypeError):
            continue
        if isinstance(branch, str) and branch:
            return branch
    return None


def _slug(*copies):
    for data in copies:
        try:
            slug = data["project"]["slug"]
        except (KeyError, TypeError):
            continue
        if isinstance(slug, str) and slug and "/" not in slug and not slug.startswith("."):
            return slug
    return None


def _on_main(checkout, branch):
    p = sh(["git", "-C", checkout, "show", "refs/remotes/origin/%s:%s" % (branch, PATH)], check=False)
    return p.stdout if p.returncode == 0 else None


def home_for(slug):
    """Zuuba's state folder for a project on this machine, or None when
    neither the setting nor the project's short name says where it is."""
    if os.environ.get("ZUUBA_HOME"):
        return os.environ["ZUUBA_HOME"]
    return os.path.expanduser(os.path.join("~", ".zuuba", slug)) if slug else None


def _last_valid(home):
    return read_json(os.path.join(home, "profile.json")) if home else {}


def default_branch(checkout):
    """What origin calls its default branch, as this checkout last heard it; None when it does not say."""
    p = sh(["git", "-C", checkout, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], check=False)
    return p.stdout.strip().split("/", 1)[-1] if p.returncode == 0 and p.stdout.strip() else None


def in_force(checkout, home=None):
    """(profile, source, problem). `source` says which copy is in force: "main
    branch", "checkout" or "last valid copy". `problem` is None unless the
    copy that should be in force was refused. Raises RuntimeError when there
    is no valid profile at all."""
    working, working_data, working_errors = None, None, []
    try:
        with open(os.path.join(checkout, PATH), encoding="utf-8") as fh:
            working = fh.read()
    except OSError:
        pass
    if working is not None:
        working_data, working_errors = _parse(working, "the checkout's profile")
    home = home or home_for(_slug(working_data))
    # Which branch is the main one is itself an answer in the profile: take it
    # from the checkout's copy, else the last valid one, else origin's default
    # (a checkout that has an old branch open has no copy of its own).
    branch = _main_branch(working_data, _last_valid(home)) or default_branch(checkout)
    main = _on_main(checkout, branch) if branch else None
    if main is not None:
        source = "main branch"
        data, errors = _parse(main, "the main branch's profile")
    elif working is not None:
        source, data, errors = "checkout", working_data, working_errors
    else:
        raise RuntimeError("no profile: expected %s in %s" % (PATH, checkout))
    if not errors:
        return data, source, None
    problem = "the profile on the %s is not valid and is not in force: %s" % (source, "; ".join(errors[:5]))
    last = _last_valid(home or home_for(_slug(data)))
    if last and not profile_check.check_profile(last):
        return last, "last valid copy", problem
    raise RuntimeError(problem)


def remember(home, profile):
    """Keep a valid profile as the copy to fall back on."""
    path = os.path.join(home, "profile.json")
    if read_json(path) != profile:
        write_json(path, profile)


def canonical(profile):
    return json.dumps(profile, indent=2, ensure_ascii=False) + "\n"


def fetch(checkout, branch):
    """Fetch `branch` from origin so `in_force` sees its latest tip.
    Raises RuntimeError when origin cannot be reached."""
    f = sh(["git", "-C", checkout, "fetch", "-q", "--no-tags", "origin", branch], check=False)
    if f.returncode != 0:
        raise RuntimeError("cannot reach origin: " + f.stderr.strip()[:200])


def save(checkout, branch, changes, why):
    """Commit `changes` ({"a.b.c": value}) to the profile on the main branch.
    Returns {"ok", ...}; ok False with "error" when the change was not saved.
    Raises RuntimeError when origin can't be reached."""
    fetch(checkout, branch)
    tip = sh(["git", "-C", checkout, "rev-parse", "refs/remotes/origin/" + branch]).stdout.strip()
    text = _on_main(checkout, branch)
    if text is None:
        return {"ok": False, "error": "the profile is not on the %s branch yet: commit %s there first" % (branch, PATH)}
    try:
        data = profile_check.parse_json(text, "the main branch's profile")
    except profile_check.Unreadable as e:
        return {"ok": False, "error": str(e)}
    for dotted, value in changes.items():
        node = data
        parts = dotted.split(".")
        if value is DELETE:
            for part in parts[:-1]:
                node = node.get(part)
                if not isinstance(node, dict):
                    break
            else:
                node.pop(parts[-1], None)
            continue
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    errors = profile_check.check_profile(data)
    if errors:
        return {"ok": False, "error": "that would leave the profile not valid: " + "; ".join(errors[:5]), "errors": errors}
    new = canonical(data)
    if new == text:
        return {"ok": True, "changed": False, "commit": tip}
    env = refs.git_env()
    blob = subprocess.run(["git", "-C", checkout, "hash-object", "-w", "--stdin"], input=new, env=env,
                          capture_output=True, text=True, check=True).stdout.strip()
    # A tree that is the tip's with one file replaced, built in an index of
    # its own: the checkout's index and files are never touched.
    index = os.path.join(sh(["git", "-C", checkout, "rev-parse", "--absolute-git-dir"]).stdout.strip(),
                         "zuuba-profile-index.%d" % os.getpid())
    ienv = dict(env, GIT_INDEX_FILE=index)
    try:
        sh(["git", "-C", checkout, "read-tree", tip], env=ienv)
        sh(["git", "-C", checkout, "update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, PATH)], env=ienv)
        tree = sh(["git", "-C", checkout, "write-tree"], env=ienv).stdout.strip()
    finally:
        if os.path.exists(index):
            os.unlink(index)
    commit = sh(["git", "-C", checkout, "commit-tree", tree, "-p", tip, "-m", why], env=env).stdout.strip()
    ref = "refs/heads/" + branch
    p = sh(["git", "-C", checkout, "push", "-q", "origin", "%s:%s" % (commit, ref)], check=False, env=env)
    held = True if p.returncode == 0 else refs.holds(checkout, ref, commit)
    if held is None:
        return {"ok": False, "error": "the push of the change to %s failed and the code host could not be asked whether "
                                      "the %s branch took it: look at that branch before changing %s again"
                                      % (PATH, branch, PATH)}
    if not held:
        return {"ok": False, "error": "the %s branch did not take the change (%s). Change %s through a pull "
                                      "request instead." % (branch, " ".join(p.stderr.split())[:200] or "push refused", PATH)}
    sh(["git", "-C", checkout, "fetch", "-q", "--no-tags", "origin", branch], check=False)
    return {"ok": True, "changed": True, "commit": commit}
