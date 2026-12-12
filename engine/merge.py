"""merge: the batch of ready changes, tested together before any of them lands.

One run of the checks covers a batch: the main branch plus every ready pull
request, merged in order in a tree that belongs to Zuuba. The engine builds
the tree and runs the profile's quick guards; the manager then runs the
profile's checks in it and lands the batch one change at a time.
"""

import datetime as dt
import json
import os
import shlex
import subprocess

import capacity
import review
from base import out, sh, write_json

MERGE_MARKER = "zuuba-merge-tree"  # in the worktree's git admin dir, where `git clean` never reaches
MERGE_ID = ["-c", "user.name=Zuuba", "-c", "user.email=zuuba@localhost"]


def gh_json(ctx, args):
    # From the checkout, so gh resolves this repository whatever directory the caller is in.
    p = sh(["gh"] + args, cwd=ctx.checkout, check=False)
    if p.returncode != 0:
        raise RuntimeError("gh %s failed: %s" % (" ".join(args[:3]), p.stderr.strip()[:300]))
    return json.loads(p.stdout)


def admin_dir(path):
    gd = sh(["git", "-C", path, "rev-parse", "--git-dir"]).stdout.strip()
    return os.path.realpath(os.path.join(path, gd))


def ensure_merge_tree(ctx):
    """The batch tree: created once, then reused (warm dependencies and caches).

    It is reset hard every batch, so it must be provably Zuuba's: a linked
    worktree of this repository, not the main checkout, carrying Zuuba's
    marker in its git admin dir. Anything else is refused, never reset."""
    root, path, upstream = ctx.checkout, ctx.merge_tree, "origin/" + ctx.main
    if path == os.path.realpath(root):
        raise RuntimeError("refusing to use the main checkout as the merge tree")
    if os.path.exists(path):
        if path not in capacity.linked_worktrees(root)[1:]:
            raise RuntimeError("%s exists but is not a worktree of this repository; refusing to reset it" % path)
        if not os.path.isfile(os.path.join(admin_dir(path), MERGE_MARKER)):
            raise RuntimeError("%s is a worktree Zuuba did not create; refusing to reset it" % path)
    else:
        # A tree deleted from disk but still registered would make `add` refuse.
        sh(["git", "-C", root, "worktree", "prune"], check=False)
        sh(["git", "-C", root, "worktree", "add", "--detach", path, upstream])
        with open(os.path.join(admin_dir(path), MERGE_MARKER), "w") as fh:
            fh.write("created by Zuuba for merge batches\n")
        # Locked so no cleanup of worktrees ever takes it.
        sh(["git", "-C", root, "worktree", "lock", "--reason", "Zuuba merge tree", path], check=False)
    return path


def build_batch(ctx, path, prs, infos):
    """Reset `path` to the main branch and merge each PR in order. Returns
    (included, excluded)."""
    sh(["git", "-C", path, "merge", "--abort"], check=False)
    sh(["git", "-C", path, "checkout", "-q", "--detach", "-f", "origin/" + ctx.main])
    sh(["git", "-C", path, "clean", "-fdq"])
    included, excluded = [], []
    for pr in prs:
        info = infos[pr]
        oid = info["headRefOid"]
        f = sh(["git", "-C", path, "fetch", "-q", "--no-tags", "origin", "pull/%d/head" % pr], check=False)
        if f.returncode != 0:
            excluded.append({"pr": pr, "why": "could not fetch its head"})
            continue
        m = sh(["git", "-C", path] + MERGE_ID + ["merge", "--no-ff", "--no-edit", "-q", "-m",
                                                "zuuba batch: #%d" % pr, oid], check=False)
        if m.returncode != 0:
            files = sh(["git", "-C", path, "diff", "--name-only", "--diff-filter=U"], check=False).stdout.split()
            sh(["git", "-C", path, "merge", "--abort"], check=False)
            excluded.append({"pr": pr, "why": "conflicts with the batch so far", "files": files})
            continue
        included.append({"pr": pr, "head": oid, "title": info.get("title")})
    return included, excluded


def command_line(ctx, command, tree):
    """A command from the profile, with its two placeholders filled in."""
    return command.replace("{tree}", shlex.quote(tree)).replace("{checkout}", shlex.quote(ctx.checkout))


def run_in_tree(ctx, command, tree):
    p = subprocess.run(command_line(ctx, command, tree), shell=True, cwd=tree, capture_output=True, text=True)
    return {"ok": p.returncode == 0, "output": (p.stdout + p.stderr).strip()[-1500:]}


def run_guards(ctx, path):
    return [dict(run_in_tree(ctx, g["command"], path), name=g["name"])
            for g in ctx.profile["code_home"]["merge"]["guards"]]


def touches(info, paths):
    return any(str(f.get("path", "")).startswith(p) for f in info.get("files") or [] for p in paths)


def cmd_merge_batch(ctx, args):
    root, merge = ctx.checkout, ctx.profile["code_home"]["merge"]
    sh(["git", "-C", root, "fetch", "-q", "--no-tags", "origin", ctx.main])
    path = ensure_merge_tree(ctx)
    excluded, infos, candidates = [], {}, []
    for pr in args.prs:
        try:
            info = gh_json(ctx, ["pr", "view", str(pr), "--json", "number,state,isDraft,baseRefName,headRefOid,title,files"])
        except (RuntimeError, ValueError) as e:
            excluded.append({"pr": pr, "why": "could not read the PR: %s" % e})
            continue
        if info.get("state") != "OPEN":
            excluded.append({"pr": pr, "why": "PR is %s" % info.get("state")})
        elif info.get("isDraft"):
            excluded.append({"pr": pr, "why": "PR is a draft"})
        elif info.get("baseRefName") != ctx.main:
            excluded.append({"pr": pr, "why": "PR targets %s, not %s" % (info.get("baseRefName"), ctx.main)})
        else:
            infos[pr] = info
            candidates.append(pr)

    included, dropped = build_batch(ctx, path, candidates, infos)
    excluded += dropped
    guards = run_guards(ctx, path) if included else []
    red = [g for g in guards if not g["ok"]]
    if red:
        # A red guard never lands. Drop every PR that touches what the guard
        # protects, rebuild without them, and guard again. (The code host lists
        # at most a PR's first 100 files; a file past that is missed here, so
        # the second run stays red and the batch is not landable: it fails
        # closed.)
        by_name = {g["name"]: g for g in merge["guards"]}
        blamed = {}
        for g in red:
            for p in included:
                if p["pr"] not in blamed and touches(infos[p["pr"]], by_name[g["name"]]["paths"]):
                    blamed[p["pr"]] = g
        for pr, g in blamed.items():
            excluded.append({"pr": pr, "why": "%s guard is red" % g["name"], "guard": g["output"]})
        if blamed:
            included, dropped = build_batch(ctx, path, [p["pr"] for p in included if p["pr"] not in blamed], infos)
            excluded += dropped
            guards = run_guards(ctx, path) if included else []

    # Every batch: a dependency change on the main branch must reach the tree.
    prepare = None
    if included and merge.get("prepare_command"):
        prepare = run_in_tree(ctx, merge["prepare_command"], path)

    upstream = "origin/" + ctx.main
    result = {
        "ok": True,
        "path": path,
        "base": sh(["git", "-C", path, "rev-parse", upstream]).stdout.strip(),
        "head": sh(["git", "-C", path, "rev-parse", "HEAD"]).stdout.strip(),
        "tree": sh(["git", "-C", path, "rev-parse", "HEAD^{tree}"]).stdout.strip(),
        "included": included,
        "excluded": excluded,
        "guards": guards,
        "prepare": prepare,
        # False: check nothing, land nothing. Either nothing merged cleanly or
        # a guard is red on what is left (the main branch itself, then).
        "landable": bool(included) and all(g["ok"] for g in guards),
        # What the manager runs next, in `path`, before anything lands.
        "checks": command_line(ctx, ctx.profile["code_home"]["checks"]["command"], path),
        "merge_method": merge["method"],
        "delete_branch": merge["delete_branch"],
        "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    write_json(ctx.path("merge-batch.json"), result)
    out(ctx.answer(result))


def cmd_check_pr(ctx, args):
    info = gh_json(ctx, ["pr", "view", str(args.pr), "--json", "state,headRefOid"])
    ok = info.get("state") == "OPEN" and info.get("headRefOid") == args.head
    why, verdict = None, None
    if info.get("state") != "OPEN":
        why = "PR is %s" % info.get("state")
    elif info.get("headRefOid") != args.head:
        why = "PR moved since the batch was built (%s, batch tested %s)" % (info.get("headRefOid", "")[:9], args.head[:9])
    else:
        # The last look before a merge: the review guard has its say here, so
        # no change lands without the review it needs whoever asks.
        verdict = review.may_merge(ctx, args.pr)
        if not verdict["may_merge"]:
            ok, why = False, "; ".join(verdict["why_not"])
    out(ctx.answer({"ok": True, "landable": ok, "why_not": why,
                    "review": verdict and {k: verdict[k] for k in ("needs_reviewer", "why", "reviewed", "notes")}}))
