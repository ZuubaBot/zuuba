"""stages: staged mode — plan, build and review each on the tool the user picked.

Saves `ai_tool.stages` straight to the profile on the project's main branch
(profilestore.py), so every machine reads the same stages without touching any
working tree.

  zuuba stages [status]
  zuuba stages on
  zuuba stages off
  zuuba stages set STAGE --driver D --model M [--effort E]
  zuuba stages clear build-hard

Zero AI tool names live here: every driver, model and effort is checked against
the shipped AI tool drivers on disk.
"""

import profilestore
import providers
from base import fail, out
from context import STAGE_OF, load_driver, shipped
from review import REFUSED

STAGES = ("plan", "build", "review")
NEXT_HINT = "every other machine needs each stage's tool ready to run workers: run zuuba up there"


def iter_stages(st):
    """Yield `(where, stage)` for every stage present in `ai_tool.stages`, in order."""
    if not isinstance(st, dict):
        return
    for name in STAGES:
        entry = st.get(name)
        if not isinstance(entry, dict):
            continue
        yield name, entry
        if name == "build" and isinstance(entry.get("hard"), dict):
            yield "build.hard", entry["hard"]


def stage_problems(where, stage):
    """List every problem with one stage's tool, model and effort."""
    driver_name = stage["driver"]
    try:
        drv = load_driver(driver_name, "ai_tool")
    except RuntimeError as e:
        return ["%s: %s" % (where, e)]

    listed = []
    for m in getattr(drv, "MODELS", ()) or ():
        if m and m not in listed:
            listed.append(m)

    local_fn = getattr(drv, "local_models", None)
    local = local_fn() if callable(local_fn) else None
    local_by_slug = {}
    if isinstance(local, list):
        for entry in local:
            if not isinstance(entry, dict):
                continue
            slug = entry.get("slug")
            if not slug:
                continue
            if slug not in listed:
                listed.append(slug)
            if slug not in local_by_slug:
                local_by_slug[slug] = entry

    problems = []
    model = stage["model"]
    if model not in listed:
        problems.append("%s: %s does not list the model %s (it takes: %s)"
                        % (where, driver_name, model, ", ".join(listed)))

    effort = stage.get("effort")
    if effort is not None:
        efforts_all = list(getattr(drv, "EFFORTS", ()) or ())
        model_efforts = getattr(drv, "MODEL_EFFORTS", None)
        if isinstance(model_efforts, dict) and model in model_efforts:
            raw_takes = list(model_efforts[model])
        elif model in local_by_slug and local_by_slug[model].get("efforts"):
            raw_takes = list(local_by_slug[model]["efforts"])
        else:
            raw_takes = list(efforts_all)
        takes = []
        for e in raw_takes:
            if e in efforts_all and e not in takes:
                takes.append(e)
        if not takes:
            problems.append("%s: %s on %s takes no effort Zuuba offers (leave --effort out), not %s"
                            % (where, model, driver_name, effort))
        elif effort not in takes:
            problems.append("%s: %s on %s takes the efforts %s, not %s"
                            % (where, model, driver_name, ", ".join(takes), effort))

    return problems


def driver_ready(name):
    """Whether `name` is ready to run headless workers on this machine, without changing anything."""
    try:
        drv = load_driver(name, "ai_tool")
    except RuntimeError as e:
        return {"ready": False, "found": str(e)}
    rows = drv.ensure_worker_ready(check=True) or []
    not_ok = [r for r in rows if r.get("state") != "ok"]
    if not_ok:
        return {"ready": False, "found": str(not_ok[0].get("found") or "")}
    return {"ready": True, "found": str(rows[0].get("found") or "") if rows else ""}


def _stage_not_ready(where, driver_name, info):
    return "%s: %s is not ready to run workers on this machine: %s" % (where, driver_name, info["found"])


def status_view(ctx):
    st = ctx.stages()
    stages_out = {}
    drivers = {}
    missing = []
    all_problems = []
    not_ready = []

    def check_ready(where, driver_name):
        if driver_name not in drivers:
            drivers[driver_name] = driver_ready(driver_name)
        if not drivers[driver_name]["ready"]:
            not_ready.append(_stage_not_ready(where, driver_name, drivers[driver_name]))

    for name in STAGES:
        entry = st.get(name)
        if not isinstance(entry, dict):
            stages_out[name] = None
            missing.append("%s is not set" % name)
            continue
        probs = stage_problems(name, entry)
        all_problems.extend(probs)
        d = entry["driver"]
        check_ready(name, d)
        if name == "plan":
            stages_out["plan"] = {
                "driver": d,
                "model": entry["model"],
                "effort": entry.get("effort"),
                "covers": ["plan", "research"],
                "problems": probs,
            }
        elif name == "review":
            stages_out["review"] = {
                "driver": d,
                "model": entry["model"],
                "effort": entry.get("effort"),
                "covers": ["review", "fix"],
                "problems": probs,
            }
        else:
            hard = entry.get("hard")
            if isinstance(hard, dict):
                hprobs = stage_problems("build.hard", hard)
                all_problems.extend(hprobs)
                hd = hard["driver"]
                check_ready("build.hard", hd)
                hard_out = {
                    "driver": hd,
                    "model": hard["model"],
                    "effort": hard.get("effort"),
                    "covers": ["build_hard"],
                    "problems": hprobs,
                }
                covers = ["build", "build_small"]
            else:
                hard_out = None
                covers = ["build", "build_small", "build_hard"]
            stages_out["build"] = {
                "driver": d,
                "model": entry["model"],
                "effort": entry.get("effort"),
                "covers": covers,
                "hard": hard_out,
                "problems": probs,
            }

    pstate = providers.load_state(ctx)
    cooldowns = providers.active_cooldowns(ctx, pstate)
    effective = {}
    for kind in STAGE_OF:
        eligible, _skipped = providers.pick_candidates(ctx, kind, state=pstate)
        effective[kind] = eligible[0] if eligible else None

    why_not = missing + all_problems + not_ready
    return {
        "ok": True,
        "on": ctx.staged(),
        "stages": stages_out,
        "drivers": drivers,
        "override": pstate.get("override"),
        "cooldowns": cooldowns,
        "effective_by_job": effective,
        "can_switch_on": not why_not,
        "why_not": why_not,
    }


def _has_options(args):
    return args.driver is not None or args.model is not None or args.effort is not None


def _reload(ctx):
    ctx.profile, ctx.profile_source, ctx.profile_problem = profilestore.in_force(ctx.checkout, ctx.home)
    ctx.entry = next(m for m in ctx.profile["machines"]["list"] if m["name"] == ctx.name)


def _refresh(ctx):
    profilestore.fetch(ctx.checkout, ctx.main)
    _reload(ctx)


def _save_and_reply(ctx, changes, why, add_next=False):
    saved = profilestore.save(ctx.checkout, ctx.main, changes, why)
    if not saved["ok"]:
        out(ctx.answer(dict(saved, saved=False)))
        return
    _reload(ctx)
    ans = dict(status_view(ctx), saved=True, changed=saved["changed"], commit=saved["commit"])
    if add_next and len(ctx.profile["machines"]["list"]) > 1:
        ans["next"] = NEXT_HINT
    out(ctx.answer(ans))


def cmd_stages(ctx, args):
    action = args.action
    if action == "status":
        if args.stage or _has_options(args):
            fail("stages status takes no stage or options", 2)
        out(ctx.answer(status_view(ctx)))
        return

    if action == "on":
        if args.stage or _has_options(args):
            fail("stages on takes no stage or options", 2)
        _refresh(ctx)
        view = status_view(ctx)
        if view["why_not"]:
            out(ctx.answer(dict(view, saved=False, refused=list(view["why_not"]))))
            raise SystemExit(REFUSED)
        _save_and_reply(ctx, {"ai_tool.stages.on": True}, "zuuba: staged mode on (the user's order)", add_next=True)
        return

    if action == "off":
        if args.stage or _has_options(args):
            fail("stages off takes no stage or options", 2)
        _refresh(ctx)
        if "stages" not in ctx.profile["ai_tool"]:
            out(ctx.answer(dict(status_view(ctx), saved=True, changed=False, commit=None)))
            return
        _save_and_reply(ctx, {"ai_tool.stages.on": False}, "zuuba: staged mode off (the user's order)")
        return

    if action == "clear":
        if args.stage != "build-hard" or _has_options(args):
            fail("stages clear takes only build-hard, with no options", 2)
        _refresh(ctx)
        build = ctx.stages().get("build")
        if not isinstance(build, dict) or "hard" not in build:
            out(ctx.answer(dict(status_view(ctx), saved=True, changed=False, commit=None)))
            return
        _save_and_reply(
            ctx,
            {"ai_tool.stages.build.hard": profilestore.DELETE},
            "zuuba: staged mode, hard building back on the build stage (the user's order)",
        )
        return

    # action == "set"
    if not args.stage:
        fail("name a stage to set (plan, build, review, build-hard)", 2)
    available = shipped("ai_tool")
    if not args.driver or args.driver not in available:
        fail("name a shipped AI tool driver (%s)" % ", ".join(available), 2)
    if not args.model:
        fail("name a model with --model", 2)
    if args.effort is not None and not args.effort:
        fail("name an effort with --effort, or leave it out", 2)

    _refresh(ctx)

    where = "build.hard" if args.stage == "build-hard" else args.stage
    candidate = {"driver": args.driver, "model": args.model}
    if args.effort is not None:
        candidate["effort"] = args.effort

    refused = []
    if args.stage == "build-hard" and not isinstance(ctx.stages().get("build"), dict):
        refused.append("set the build stage first")
    refused.extend(stage_problems(where, candidate))
    if ctx.staged():
        info = driver_ready(args.driver)
        if not info["ready"]:
            refused.append(_stage_not_ready(where, args.driver, info))
    if refused:
        out(ctx.answer(dict(status_view(ctx), saved=False, refused=refused)))
        raise SystemExit(REFUSED)

    changes = {}
    if "stages" not in ctx.profile["ai_tool"]:
        changes["ai_tool.stages.on"] = False
    if args.stage == "build-hard":
        changes["ai_tool.stages.build.hard"] = candidate
        label = "hard building"
    else:
        prefix = "ai_tool.stages." + args.stage
        changes[prefix + ".driver"] = args.driver
        changes[prefix + ".model"] = args.model
        changes[prefix + ".effort"] = args.effort if args.effort is not None else profilestore.DELETE
        label = args.stage + " stage"
    picked = "%s %s%s" % (args.driver, args.model, " " + args.effort if args.effort is not None else "")
    why = "zuuba: staged mode, %s -> %s (the user's order)" % (label, picked)
    _save_and_reply(ctx, changes, why)
