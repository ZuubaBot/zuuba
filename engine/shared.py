"""shared: what the manager has earned and what the user has put on hold.

Both must survive the manager moving to another machine, so they are kept on
the code host (refs.SHARED), not in a file on one machine.

Powers. Every power in the profile (release.powers) starts at "propose" and
moves up one level after the profile's number of clean runs, never past the
ceiling the profile sets for it. The profile holds the ceiling; this holds how
far each power has climbed.

Holds. "dispatch" on: no new work is started. "releases" on: nothing is
released without the user. The engine records them; the manager obeys them.
"""

import copy

import refs
from base import fail, out

LEVELS = ["propose", "heads_up", "alone"]
HOLDS = ("dispatch", "releases")


def read(ctx):
    sha, data = refs.read(ctx.checkout, refs.SHARED)
    return sha, data or {}


def update(ctx, change):
    """Apply `change` to the shared state and save it, reading again if
    another machine saved first."""
    for _attempt in range(5):
        sha, data = read(ctx)
        new = copy.deepcopy(data)
        change(new)
        if new == data or refs.write(ctx.checkout, refs.SHARED, sha, new):
            return new
    raise RuntimeError("the shared state kept moving under this change; try again")


def earned(data, name):
    st = (data.get("powers") or {}).get(name) or {}
    level = st.get("level") if st.get("level") in LEVELS else LEVELS[0]
    try:
        clean = max(int(st.get("clean_runs") or 0), 0)
    except (TypeError, ValueError):
        clean = 0
    return level, clean


def view(ctx, data):
    release = ctx.profile["release"]
    powers = {}
    for name, ceiling in release["powers"].items():
        level, clean = earned(data, name)
        # A ceiling lowered in the profile takes effect at once.
        level = LEVELS[min(LEVELS.index(level), LEVELS.index(ceiling))]
        powers[name] = {"level": level, "ceiling": ceiling, "clean_runs": clean,
                        "runs_to_next": None if level == ceiling else max(release["clean_runs_per_step"] - clean, 0)}
    holds = {h: bool((data.get("holds") or {}).get(h)) for h in HOLDS}
    return {"ok": True, "powers": powers, "holds": holds, "heads_up_minutes": release["heads_up_minutes"]}


def cmd_power(ctx, args):
    ceilings = ctx.profile["release"]["powers"]
    if args.action == "status":
        out(ctx.answer(view(ctx, read(ctx)[1])))
        return
    if args.name not in ceilings:
        fail("name a power: %s" % ", ".join(sorted(ceilings)), 2)
    name, ceiling = args.name, ceilings[args.name]
    if args.action == "set":
        if args.level not in LEVELS:
            fail("a level is one of: %s" % ", ".join(LEVELS), 2)
        if LEVELS.index(args.level) > LEVELS.index(ceiling):
            out(ctx.answer({"ok": False, "error": "the profile lets %s climb no further than %s" % (name, ceiling)}))
            return

        def change(data):
            data.setdefault("powers", {})[name] = {"level": args.level, "clean_runs": 0}
    else:  # clean: one more run without a surprise
        per = ctx.profile["release"]["clean_runs_per_step"]

        def change(data):
            level, clean = earned(data, name)
            level = LEVELS[min(LEVELS.index(level), LEVELS.index(ceiling))]
            clean += 1
            if level != ceiling and clean >= per:
                level, clean = LEVELS[LEVELS.index(level) + 1], 0
            data.setdefault("powers", {})[name] = {"level": level, "clean_runs": clean}
    out(ctx.answer(view(ctx, update(ctx, change))))


def cmd_hold(ctx, args):
    if args.action == "status":
        out(ctx.answer(view(ctx, read(ctx)[1])))
        return
    if args.name not in HOLDS:
        fail("name a hold: %s" % ", ".join(HOLDS), 2)

    def change(data):
        data.setdefault("holds", {})[args.name] = args.action == "on"
    out(ctx.answer(view(ctx, update(ctx, change))))
