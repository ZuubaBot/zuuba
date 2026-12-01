#!/usr/bin/env python3
"""zuuba: the engine, the half of Zuuba with no AI inside.

The manager is a long-running AI session that hands work to worker sessions,
lands their changes behind one run of the checks, and reports to the user.
Everything in that which must give the same answer every time lives here
instead of in a model's judgement:

  context              which project and machine this is, and the names Zuuba
                       uses for its sessions there
  profile              the profile in force, and which copy it came from
  clock                the time in the project's own time zone, whether these are
                       quiet hours, and everything the profile schedules
  health               where the project stands on the health ladder: each rung met,
                       not met or cannot tell, with the evidence, and the next one
  load                 this machine's capacity: workers, the check queue, memory
  spawn NAME --brief F [--job KIND] [--size small|standard|hard]
                       start a worker session in the background on the model
                       the profile gives that job (refuses a duplicate name, a
                       machine at capacity, a spent budget)
  resume NAME --message M   continue a worker whose process stopped, with M
  stop NAME            stop a worker and wait until it is gone
  pending              every session in the project waiting on input (and what
                       it asks), and every one that went idle with a final
                       message not reported before
  usage [--hours N]    AI spend per session over the window
  budget [--set-...]   today's spend by the manager and its workers against the
                       profile's budget; --set-* saves a new number to the
                       profile on the main branch
  merge-batch PR...    build the merge tree: the main branch plus every ready
                       PR, so one run of the checks covers them all
  check-pr PR SHA      is the PR still open and still at the head the batch tested
  power status|clean NAME|set NAME LEVEL   how far each power has climbed;
                       count a clean run; set a level on the user's word
  hold status|on NAME|off NAME   the user's holds on dispatch and on releases
  release check [--urgent]   may a release start now (windows, the daily limit,
                       the user's hold), and how: propose, heads-up or alone
  release record       count one release as started
  start                start the manager itself (idempotent), with its chat
                       channel, and keep the machine awake on power while it runs
  restart [--dry-run]  stop the Zuuba session this machine runs (the manager or
                       its relay), wait till it is gone, start a fresh one
                       through one watch pass (same lease, no failover)
  pair CODE            approve the code the chat channel sent you
  watch                every few minutes from a background job: hold the lease
                       and keep the manager up, or stand by with the relay and
                       take over when the lease goes stale
  lease status|handoff --to MACHINE|pause|resume   who runs the manager, and
                       which machines checked in; move it (on the user's word,
                       only to a machine that checked in lately); pause stops
                       it on every machine until resume
  install --name NAME  record which of the profile's machines this is, and
                       install its watcher
  rename NAME          give this machine another of the profile's names: the
                       lease and the relay follow, so nothing fails over

Every subcommand prints JSON on stdout. Exit 0 = the answer is in the JSON
(including "no, at capacity"); exit 2 = bad usage; exit 1 = could not answer.

Every setting comes from the project's profile (profile/schema.json). The
project is found from --checkout, else --project, else the working directory
(context.py). The engine reaches the AI tool, the chat channel and the machine
only through their drivers (drivers/README.md).

Settings (environment) are for where things are on this machine, and tests:
  ZUUBA_HOME            Zuuba's state folder for the project (default ~/.zuuba/<project>)
  ZUUBA_CHECK_SLOT_DIR  the check queue's folder (default /tmp/zuuba-<project>-check-slots)
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import capacity  # noqa: E402
import failover  # noqa: E402
import health  # noqa: E402
import merge  # noqa: E402
import shared  # noqa: E402
import spend  # noqa: E402
import timing  # noqa: E402
import workers  # noqa: E402
from base import fail, out  # noqa: E402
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
                              "worker": "%s-w-<issue>-<words>" % ctx.slug}}))


def cmd_profile(ctx, _args):
    out(ctx.answer({"ok": True, "source": ctx.profile_source, "profile": ctx.profile}))


def cmd_load(ctx, _args):
    out(ctx.answer(capacity.machine_load(ctx)))


def cmd_pair(ctx, args):
    try:
        out(ctx.answer(ctx.chat.pair(args.code, ctx.chat_dir)))
    except ValueError as e:
        fail(str(e), 2)


HANDLERS = {
    "context": cmd_context, "profile": cmd_profile, "clock": timing.cmd_clock, "health": health.cmd_health,
    "load": cmd_load,
    "release": timing.cmd_release, "spawn": workers.cmd_spawn,
    "resume": workers.cmd_resume, "stop": workers.cmd_stop, "pending": workers.cmd_pending, "usage": spend.cmd_usage,
    "budget": spend.cmd_budget, "merge-batch": merge.cmd_merge_batch, "check-pr": merge.cmd_check_pr,
    "power": shared.cmd_power, "hold": shared.cmd_hold, "start": workers.cmd_start,
    "restart": failover.cmd_restart, "pair": cmd_pair, "watch": failover.cmd_watch, "lease": failover.cmd_lease,
    "install": failover.cmd_install, "rename": failover.cmd_rename,
}
# Commands a machine can run before it has said which machine it is.
NO_MACHINE = ("install", "profile", "context", "clock", "health")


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
    sp = sub.add_parser("spawn")
    sp.add_argument("name")
    sp.add_argument("--brief", required=True)
    sp.add_argument("--job", default="build", choices=[j for j in ("plan", "build", "review", "procedure",
                                                                   "log_reading", "research")],
                    help="the kind of job, which picks the model from the profile")
    sp.add_argument("--size", default="standard", choices=["small", "standard", "hard"],
                    help="for a building job: how big and risky the task is")
    sp.add_argument("--cwd")
    sp.add_argument("--force", action="store_true", help="dispatch even at capacity (never past the budget)")
    rp = sub.add_parser("resume")
    rp.add_argument("name")
    rp.add_argument("--message", required=True)
    sw = sub.add_parser("stop")
    sw.add_argument("name")
    pd = sub.add_parser("pending")
    pd.add_argument("--peek", action="store_true", help="report finished sessions without marking them seen")
    pd.add_argument("--ack", nargs="+", metavar="ID=KEY", help="mark these finished messages seen")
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
    rl = sub.add_parser("release")
    rl.add_argument("action", choices=["check", "record"])
    rl.add_argument("--urgent", action="store_true", help="a fix for a production fault")
    st = sub.add_parser("start")
    st.add_argument("--no-channel", action="store_true", help="start without the chat channel")
    st.add_argument("--allow-sleep", action="store_true")
    rs = sub.add_parser("restart")
    rs.add_argument("--dry-run", action="store_true", help="say what would be stopped; stop and start nothing")
    pp = sub.add_parser("pair")
    pp.add_argument("code")
    wp = sub.add_parser("watch")
    wp.add_argument("--dry-run", action="store_true", help="move the lease but start and stop nothing")
    lp = sub.add_parser("lease")
    lp.add_argument("action", choices=["status", "handoff", "pause", "resume"])
    lp.add_argument("--to")
    ip = sub.add_parser("install")
    ip.add_argument("--name", help="which of the profile's machines this is")
    rn = sub.add_parser("rename")
    rn.add_argument("name", help="this machine's new name, one of the profile's")
    return ap


def main(argv):
    args = parser().parse_args(argv)
    try:
        ctx = Context(args.checkout, args.project, need_machine=args.cmd not in NO_MACHINE)
        HANDLERS[args.cmd](ctx, args)
    except RuntimeError as e:
        fail(str(e))


if __name__ == "__main__":
    main(sys.argv[1:])
