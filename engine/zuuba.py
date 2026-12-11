#!/usr/bin/env python3
"""zuuba: the engine, the half of Zuuba with no AI inside.

The manager is a long-running AI session that hands work to worker sessions,
lands their changes behind one run of the checks, and reports to the user.
Everything in that which must give the same answer every time lives here
instead of in a model's judgement:

  context              which project and machine this is, the names Zuuba uses
                       for its sessions there, and the model and effort each
                       kind of job runs on
  profile              the profile in force, and which copy it came from
  clock                the time in the project's own time zone, whether these are
                       quiet hours, and everything the profile schedules
  health               where the project stands on the health ladder: each rung met,
                       not met or cannot tell, with the evidence, and the next one
  load                 this machine's capacity: workers, the check queue, memory
  sessions [--local]   open project sessions on this machine (including desktop
                       sessions) and recent check-ins from other machines
  spawn NAME --brief F [--job KIND] [--size small|standard|hard] [--driver NAME]
                       start a worker session in the background on the model
                       the profile gives that job (refuses a duplicate name, a
                       machine at capacity, a spent budget; fails over along
                       ai_tool.fallback on quota limits or per-driver caps)
  resume NAME --message M   continue a worker whose process stopped, with M,
                       on the model and effort it was started on
  stop NAME            stop a worker and wait until it is gone
  pending              every session in the project waiting on input (and what
                       it asks), and every one that went idle with a final
                       message not reported before
                       (--peek: mark nothing seen; --peek --new: only what an
                       earlier --new did not report)
  remote MACHINE OP [ARGS] [--wait S]   an order to another checked-in machine,
                       carried out there by its watcher, from the machine that
                       runs the manager: spawn NAME --brief F [--job K] [--size S]
                       [--driver D], load, pending [--cached: what its watcher
                       last posted, no order sent], ack ID=KEY..., resume NAME
                       --message M, stop NAME, desktop (the owner's session
                       command on standard input); waits up to S seconds
                       (default 60) for the answer, else says it is queued;
                       result ID reads an answer later
  receive-order        accept one sealed worker order via a restricted SSH key
  desktop [TEXT]       the owner's session command (session progress, send,
                       stop, resume), TEXT or standard input, against open
                       desktop sessions here or on another checked-in machine
  usage [--hours N]    AI spend per session over the window
  budget [--set-...]   today's spend by the manager and its workers against the
                       profile's budget; --set-* saves a new number to the
                       profile on the main branch
  merge-batch PR...    build the merge tree: the main branch plus every ready
                       PR, so one run of the checks covers them all
  check-pr PR SHA      is the PR still open, still at the head the batch tested,
                       and reviewed as far as it needs to be
  checks before-review|merge|release [--force] [--tree PATH] [--base COMMIT]
                       run the profile's checks for that moment, holding one
                       place in this machine's check queue; a repeat on an
                       unchanged state of the code is not run, and the answer
                       on record comes back (--force: a run the user asked for
                       by name, never recorded)
  review size [--pr PR] [--base REF]   lines of code and code files in a change,
                       leaving out what the profile lists as not code
  review needs PR      does this change need a reviewer of its own, and why
  review record PR [--head SHA] [--by WHO] [--waive WHY]
                       record a clean verdict on the change, for its head
                       commit (--waive: the user said to merge without one)
  review check [PR]    may it merge: no review needed, or a verdict recorded
                       for its head; and not past the largest size of one change
  worktrees clean [--dry-run] [--if-older-than MINUTES]
                       remove worktrees and local branches whose work has
                       landed and that have gone idle; never one with
                       uncommitted work, never Zuuba's own merge tree
  guard commit-subject FILE | guard push REMOTE
                       what git's own hooks run (guards/git-hooks/): a commit
                       must say what it changed; work that needs a reviewer
                       never goes straight to the main branch
  power status|clean NAME|set NAME LEVEL   how far each power has climbed;
                       count a clean run; set a level on the user's word
  hold status|on NAME|off NAME   the user's holds on dispatch and on releases
  provider status|use NAME|auto|cooldown NAME|clear NAME
                       live AI tool provider override and quota cooldowns,
                       shared across machines
  stages [status] | on | off | set STAGE --driver D --model M [--effort E] | clear build-hard
                       staged mode: plan, build and review each on a tool, model
                       and effort the user picked; on, off, set and clear save
                       to the profile on the main branch
  delegate status|on|off|auto [--idle-minutes N]|answer [ID] TEXT
                       control autonomous question answering on the owner's
                       behalf (default: auto after 5 min idle) and deliver
                       owner replies to escalated sessions across machines
  answer --provider P --event dialog|stop [--session-id ID] [--title T]
                       called by AI tool hooks when a session asks a question
  release check [--urgent] [--override]   may a release start now (windows, the
                       daily limit, the user's hold), and how: propose, heads-up
                       or alone (--override: one-time user override)
  release record       count one release as started
  start                start the manager itself (idempotent), with its chat
                       channel, and keep the machine awake on power while it runs
  restart [--dry-run]  stop the Zuuba session this machine runs (the manager, or
                       a leftover relay), wait till it is gone, start a fresh one
                       through one watch pass (same lease, no failover); a
                       machine that stands by runs no session
  pair CODE            approve the code the chat channel sent you
  say [TEXT] [--reply-to ID]   send the user a message written in Markdown,
                       formatted the way the chat channel shows it (TEXT, or
                       standard input when it is left out)
  watch                every few minutes from a background job: hold the lease
                       and keep the manager up, or stand by, carrying out the
                       manager's orders, and take over when the lease goes stale
                       (--listen: keep listening until the next pass)
  lease status|handoff --to MACHINE|pause|resume   who runs the manager, and
                       which machines checked in; move it (on the user's word,
                       only to a machine that checked in lately); pause stops
                       it on every machine until resume
  install --name NAME  record which of the profile's machines this is, and
                       install its watcher
  up [--name NAME] [--check] [--no-update]
                       everything a machine needs before the manager can run
                       there, in one command that is safe to run again: the
                       tools, this command on PATH, the skills and hooks where
                       the AI tool finds them, git's hooks, the chat channel's
                       bridge, install, one restart, the watcher proven from
                       the background job runner, and pairing (--check: change
                       nothing and say what each step finds)
  setup read | setup check [FILE]
                       for the setup playbook: every answer a program can read
                       for a proposed profile, with where it was read; and
                       whether a proposed profile is valid, written in the
                       engine's own layout when it is
  tools [--tool NAME]  every shipped AI tool driver: its declared models,
                       efforts, per-model efforts, default jobs, token weights,
                       official doc sources, local readiness, local model
                       catalog, when its guide was last checked, and the
                       project's jobs and stages
  rename NAME          give this machine another of the profile's names: the
                       lease and its orders follow, so nothing fails over

Every subcommand prints JSON on stdout. Exit 0 = the answer is in the JSON
(including "no, at capacity"); exit 2 = bad usage; exit 1 = could not answer.
The guards (checks, review check, review record, guard) add one more: exit 3 =
refused, or the checks did not pass. The reason is in the JSON. A hook or a CI
job can then stop on 3 and tell "no" apart from "could not answer". `setup
check` exits 3 the same way for a proposed profile that is not valid. `stages
on` and `stages set` exit 3 the same way for a setting they refuse.

Every setting comes from the project's profile (profile/schema.json). The
project is found from --checkout, else --project, else the working directory
(context.py). The engine reaches the AI tool, the chat channel and the machine
only through their drivers (drivers/README.md).

Settings (environment) are for where things are on this machine, and tests:
  ZUUBA_HOME            Zuuba's state folder for the project (default ~/.zuuba/<project>)
  ZUUBA_CHECK_SLOT_DIR  the check queue's folder (default /tmp/zuuba-<project>-check-slots)
  ZUUBA_CHECK_SLOT      set by `checks` for the command it runs: a project's own
                        check script can tell from it that it holds a place
  ZUUBA_NO_UPDATE       `up` leaves the AI tool and every checkout as they are
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import capacity  # noqa: E402
import checks  # noqa: E402
import delegate  # noqa: E402
import desktop_commands  # noqa: E402
import failover  # noqa: E402
import gitguard  # noqa: E402
import health  # noqa: E402
import merge  # noqa: E402
import orders  # noqa: E402
import providers  # noqa: E402
import refs  # noqa: E402
import review  # noqa: E402
import session_inventory  # noqa: E402
import setup  # noqa: E402
import shared  # noqa: E402
import spend  # noqa: E402
import stages  # noqa: E402
import timing  # noqa: E402
import tools  # noqa: E402
import up  # noqa: E402
import workers  # noqa: E402
import worktrees  # noqa: E402
from base import manager_message, fail, out  # noqa: E402
from context import Context  # noqa: E402


def cmd_context(ctx, _args):
    out(ctx.answer({"ok": True, "project": ctx.profile["project"]["name"], "slug": ctx.slug, "machine": ctx.name,
                    "role": ctx.role, "checkout": ctx.checkout, "home": ctx.home,
                    "profile_source": ctx.profile_source, "main_branch": ctx.main,
                    # How the manager does things in this project's AI tool: read it once at the start.
                    "tool_guide": ctx.tool_guide(),
                    # The rulebooks in force (the shipped default, or the project's copy) and the project's additions.
                    "rulebooks": ctx.rulebooks(),
                    "names": {"manager": ctx.manager, "relay": ctx.relay() if ctx.name else None,
                              "worker": "%s-w-<issue>-<words>" % ctx.slug},
                    # What to start a helper on: its kind of job's model and effort.
                    "jobs": ctx.jobs(),
                    "stages": ctx.stages_summary()}))


def cmd_profile(ctx, _args):
    out(ctx.answer({"ok": True, "source": ctx.profile_source, "profile": ctx.profile}))


def cmd_desktop(ctx, args):
    request = sys.stdin.read() if args.request is None else args.request
    out(ctx.answer({"reply": desktop_commands.cli(ctx, request)}))


def cmd_load(ctx, _args):
    out(ctx.answer(capacity.machine_load(ctx)))


def cmd_pair(ctx, args):
    try:
        out(ctx.answer(ctx.chat.pair(args.code, ctx.chat_dir)))
    except ValueError as e:
        fail(str(e), 2)


def cmd_say(ctx, args):
    text = args.text if args.text is not None else sys.stdin.read()
    if not text.strip():
        fail("nothing to say: give the message, or pipe it in", 2)
    try:
        _, lease = refs.read(ctx.checkout, refs.LEASE)
    except RuntimeError:
        lease = None
    out(ctx.answer(ctx.chat.send(manager_message("Update", ctx.manager, text), failover.owner_id(ctx, lease), ctx.chat_dir, reply_to=args.reply_to)))


HANDLERS = {
    "context": cmd_context, "profile": cmd_profile, "clock": timing.cmd_clock, "health": health.cmd_health,
    "load": cmd_load, "sessions": session_inventory.cmd_sessions, "desktop": cmd_desktop,
    "release": timing.cmd_release, "spawn": workers.cmd_spawn, "remote": orders.cmd_remote, "receive-order": orders.order_ssh.cmd_receive,
    "resume": workers.cmd_resume, "stop": workers.cmd_stop, "pending": workers.cmd_pending, "usage": spend.cmd_usage,
    "budget": spend.cmd_budget, "merge-batch": merge.cmd_merge_batch, "check-pr": merge.cmd_check_pr,
    "power": shared.cmd_power, "hold": shared.cmd_hold, "provider": providers.cmd_provider,
    "stages": stages.cmd_stages,
    "delegate": delegate.cmd_delegate, "answer": delegate.cmd_answer,
    "start": workers.cmd_start,
    "restart": failover.cmd_restart, "pair": cmd_pair, "say": cmd_say, "watch": failover.cmd_watch,
    "lease": failover.cmd_lease,
    "install": failover.cmd_install, "rename": failover.cmd_rename,
    "checks": checks.cmd_checks, "review": review.cmd_review, "worktrees": worktrees.cmd_worktrees,
    "guard": gitguard.cmd_guard,
}
# Commands that run before the project has a profile at all. Each finds the
# project itself, and is handed only what was typed.
WITHOUT_PROFILE = {"up": up.cmd_up, "setup": setup.cmd_setup, "tools": tools.cmd_tools}
# What git sets for a hook it runs. They pin every git command to the tree the
# hook was started in; the engine looks at other trees too, so they are taken
# out of the environment and handed to the one guard that needs them.
GIT_PINS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_IMPLICIT_WORK_TREE")
# Commands a machine can run before it has said which machine it is. The guards
# are among them: a check on the code host's own runners has no machine file.
NO_MACHINE = ("install", "profile", "context", "clock", "health", "checks", "review", "worktrees", "guard")


def parser():
    ap = argparse.ArgumentParser(prog="zuuba", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkout", help="the project's main checkout")
    ap.add_argument("--project", help="the project's short name, when not run from inside its checkout")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("context")
    sub.add_parser("profile")
    sub.add_parser("clock")
    sub.add_parser("health")
    sub.add_parser("load")
    ss = sub.add_parser("sessions")
    ss.add_argument("--local", action="store_true", help="only this machine, skipping peer check-ins")
    sub.add_parser("desktop", help="the owner's session command: progress, send, stop or resume").add_argument(
        "request", nargs="?")
    sp = sub.add_parser("spawn")
    sp.add_argument("name")
    sp.add_argument("--brief", required=True)
    sp.add_argument("--job", default="build", choices=list(orders.SPAWN_JOBS),
                    help="the kind of job, which picks the model from the profile")
    sp.add_argument("--size", default="standard", choices=["small", "standard", "hard"],
                    help="for a building job: how big and risky the task is")
    sp.add_argument("--driver", help="override the AI tool driver for this worker")
    sp.add_argument("--cwd")
    sp.add_argument("--force", action="store_true", help="dispatch even at capacity (never past the budget)")
    rp = sub.add_parser("resume")
    rp.add_argument("name")
    rp.add_argument("--message", required=True)
    rp.add_argument("--expect-session", help="refuse if the named worker has a different session ID")
    sw = sub.add_parser("stop")
    sw.add_argument("name")
    pd = sub.add_parser("pending")
    pd.add_argument("--peek", action="store_true", help="report finished sessions without marking them seen")
    pd.add_argument("--ack", nargs="+", metavar="ID=KEY", help="mark these finished messages seen")
    pd.add_argument("--new", action="store_true",
                    help="with --peek: leave out what an earlier --new already reported")
    ro = sub.add_parser("remote", help="an order to another checked-in machine, carried out by its watcher")
    ro.add_argument("machine", help="the machine, as zuuba lease status lists it under checked_in")
    ro.add_argument("op", choices=list(orders.OPS) + ["result"])
    ro.add_argument("args", nargs="*", help="spawn, resume, stop: the worker's name; ack: ID=KEY pairs; "
                                            "result: the order's id; desktop: the command (else standard input)")
    ro.add_argument("--brief", help="spawn: the brief file")
    ro.add_argument("--job", default="build", choices=list(orders.SPAWN_JOBS), help="spawn: the kind of job")
    ro.add_argument("--size", default="standard", choices=list(orders.SIZES), help="spawn: for a building job")
    ro.add_argument("--driver", help="spawn: override the AI tool driver for this worker")
    ro.add_argument("--message", help="resume or resume-session: what to tell the worker")
    ro.add_argument("--expect-session", help="resume-session: the exact session to resume")
    ro.add_argument("--wait", type=int, default=60, help="seconds to wait for the answer (default 60)")
    ro.add_argument("--cached", action="store_true",
                    help="pending: what the machine's watcher last posted, without sending an order")
    sub.add_parser("receive-order", help="receive one sealed order from a restricted SSH key")
    up = sub.add_parser("usage")
    up.add_argument("--hours", type=float, default=24)
    up.add_argument("--top", type=int, default=12)
    bp = sub.add_parser("budget")
    bp.add_argument("--set-day", type=float, help="the daily cap, in the profile's unit")
    bp.add_argument("--set-worker-cap", type=float)
    bp.add_argument("--set-worker-warn", type=float)
    mb = sub.add_parser("merge-batch")
    mb.add_argument("prs", nargs="+", type=int)
    cp = sub.add_parser("check-pr")
    cp.add_argument("pr", type=int)
    cp.add_argument("head")
    pw = sub.add_parser("power")
    pw.add_argument("action", choices=["status", "clean", "set"])
    pw.add_argument("name", nargs="?")
    pw.add_argument("level", nargs="?")
    hp = sub.add_parser("hold")
    hp.add_argument("action", choices=["status", "on", "off"])
    hp.add_argument("name", nargs="?", choices=list(shared.HOLDS))
    pv = sub.add_parser("provider")
    pv.add_argument("action", choices=["status", "use", "auto", "cooldown", "clear"])
    pv.add_argument("driver", nargs="?", help="shipped AI tool driver name")
    pv.add_argument("--minutes", type=int, help="cooldown: duration in minutes")
    pv.add_argument("--reason", help="cooldown: why the provider was cooled down")
    sg = sub.add_parser("stages", help="staged mode: plan, build and review each on a tool, model and effort the user picked")
    sg.add_argument("action", nargs="?", default="status", choices=["status", "on", "off", "set", "clear"])
    sg.add_argument("stage", nargs="?", choices=["plan", "build", "review", "build-hard"],
                    help="set: the stage (build-hard: hard building tasks); clear: build-hard")
    sg.add_argument("--driver", help="set: the AI tool driver")
    sg.add_argument("--model", help="set: the model, by the tool's own name")
    sg.add_argument("--effort", help="set: the effort, by the tool's own name (left out: none)")
    dl = sub.add_parser("delegate")
    dl.add_argument("action", choices=["status", "on", "off", "auto", "answer"])
    dl.add_argument("id", nargs="?", help="answer: escalation ID (optional when one is open)")
    dl.add_argument("text", nargs="*", help="answer: reply text")
    dl.add_argument("--idle-minutes", type=int, help="auto: idle minutes before activating (default 5)")
    an = sub.add_parser("answer")
    an.add_argument("--provider", required=True, help="AI tool driver invoking this hook")
    an.add_argument("--event", required=True, choices=["dialog", "stop"])
    an.add_argument("--session-id")
    an.add_argument("--title")
    an.add_argument("--cwd")
    an.add_argument("--text")
    an.add_argument("--wait-seconds", type=int, help="seconds to wait for an owner reply on escalation")
    rl = sub.add_parser("release")
    rl.add_argument("action", choices=["check", "record"])
    rl.add_argument("--urgent", action="store_true", help="a fix for a production fault")
    rl.add_argument("--override", action="store_true",
                    help="one-time override of release windows and daily cap on the user's explicit word")
    st = sub.add_parser("start")
    st.add_argument("--no-channel", action="store_true", help="start without the chat channel")
    st.add_argument("--allow-sleep", action="store_true")
    rs = sub.add_parser("restart")
    rs.add_argument("--dry-run", action="store_true", help="say what would be stopped; stop and start nothing")
    pp = sub.add_parser("pair")
    pp.add_argument("code")
    sy = sub.add_parser("say")
    sy.add_argument("text", nargs="?", help="the message; read from standard input when left out")
    sy.add_argument("--reply-to", help="the id of the user's message this answers")
    wp = sub.add_parser("watch")
    wp.add_argument("--listen", action="store_true",
                    help="keep listening between scheduled watches: the backup inbox, owner replies, orders")
    wp.add_argument("--dry-run", action="store_true", help="move the lease but start and stop nothing")
    lp = sub.add_parser("lease")
    lp.add_argument("action", choices=["status", "handoff", "pause", "resume"])
    lp.add_argument("--to")
    ip = sub.add_parser("install")
    ip.add_argument("--name", help="which of the profile's machines this is")
    rn = sub.add_parser("rename")
    rn.add_argument("name", help="this machine's new name, one of the profile's")
    ck = sub.add_parser("checks")
    ck.add_argument("kind", choices=list(checks.SETTING))
    ck.add_argument("--force", action="store_true", help="a run the user asked for by name: never refused, never recorded")
    ck.add_argument("--tree", help="the tree to check (default: the one this is run in)")
    ck.add_argument("--base", metavar="COMMIT", help="the commit to measure from, when the project's command has {base}")
    rv = sub.add_parser("review")
    rv.add_argument("action", choices=["size", "needs", "record", "check"])
    rv.add_argument("pr", nargs="?", help="a change: its number, its address or its branch (check: default, the "
                                           "change of the branch checked out here)")
    rv.add_argument("--pr", dest="pr_option", metavar="PR", help="size: measure this change on the code host")
    rv.add_argument("--base", help="size: measure against this instead of the main branch")
    rv.add_argument("--head", help="record: the commit that was reviewed; refused if the change has moved past it")
    rv.add_argument("--by", help="record: who reviewed")
    rv.add_argument("--waive", metavar="WHY", help="record: the user said to merge without the review, and why")
    wt = sub.add_parser("worktrees")
    wt.add_argument("action", choices=["clean"])
    wt.add_argument("--dry-run", action="store_true", help="say what would go and why each of the rest stays")
    wt.add_argument("--if-older-than", type=int, metavar="MINUTES", help="do nothing if a cleanup ran this lately")
    bring = sub.add_parser("up")
    bring.add_argument("--name", help="which of the profile's machines this is (needed the first time)")
    bring.add_argument("--check", action="store_true", help="change nothing; say what each step finds")
    bring.add_argument("--no-update", action="store_true",
                       help="leave the AI tool, Zuuba's own checkout and the project's as they are")
    bring.add_argument("--tool", help="before the project has a profile: the AI tool this machine uses")
    bring.add_argument("--updated-from", help=argparse.SUPPRESS)   # set by `up` when it starts itself again
    su = sub.add_parser("setup")
    su.add_argument("action", choices=["read", "check"])
    su.add_argument("file", nargs="?", help="check: the proposed profile (default: the one in the tree this is run in)")
    su.add_argument("--tool", help="read: the AI tool the project uses, when Zuuba ships more than one")
    tl = sub.add_parser("tools")
    tl.add_argument("--tool", help="inspect one shipped AI tool driver (default: all)")
    gd = sub.add_parser("guard")
    gd.add_argument("action", choices=["commit-subject", "push"])
    gd.add_argument("target", help="commit-subject: the file holding the message; push: the remote's name")
    gd.add_argument("location", nargs="?", help="push: the remote's address, as git gives it")
    return ap


def main(argv):
    args = parser().parse_args(argv)
    args.git_pins = {name: os.environ.pop(name) for name in GIT_PINS if name in os.environ}
    args.argv = list(argv)
    try:
        if args.cmd in WITHOUT_PROFILE:
            WITHOUT_PROFILE[args.cmd](args)
            return
        ctx = Context(args.checkout, args.project, need_machine=args.cmd not in NO_MACHINE)
        HANDLERS[args.cmd](ctx, args)
    except RuntimeError as e:
        fail(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
