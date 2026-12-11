"""tools: inspect every shipped AI tool driver, its models, sources and guides.

  zuuba tools [--tool NAME]

Runs with or without a project profile (it works inside Zuuba's own checkout
and inside any project). Never calls the network: it reports the current
declared models, efforts, per-model efforts (`model_efforts`), default jobs,
token weights, official documentation URLs (`sources`), local installation
readiness, local model catalog when a driver exposes one, when each driver's
guide was last checked, and the project profile's jobs and stages.
"""

import os
import re

import profilestore
from base import fail, out
from context import load_driver, primary_checkout, shipped
from profilestore import ROOT

CHECKED_RE = re.compile(r"Checked[^\n]*?\b(20\d{2}-\d{2}-\d{2})\b")


def guide_checked(path):
    """Latest YYYY-MM-DD date stamped in a driver's guide, or None."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return None
    dates = CHECKED_RE.findall(text)
    return max(dates) if dates else None


def inspect_driver(name):
    drv = load_driver(name, "ai_tool")
    folder = os.path.join(ROOT, "drivers", name)
    driver_file = os.path.join(folder, "driver.py")
    guide_file = os.path.join(folder, "guide.md")
    hooks_dir = os.path.join(folder, "hooks")
    try:
        ready = drv.ready()
    except Exception as e:
        ready = [{"what": "the AI tool", "state": "failed", "found": str(e)}]
    local_fn = getattr(drv, "local_models", None)
    try:
        local = local_fn() if callable(local_fn) else None
    except Exception:
        local = None
    raw_me = getattr(drv, "MODEL_EFFORTS", None)
    model_efforts = {m: list(es) for m, es in raw_me.items()} if isinstance(raw_me, dict) else None
    return {
        "driver_file": driver_file,
        "guide_file": guide_file,
        "hooks_dir": hooks_dir if os.path.isdir(hooks_dir) else None,
        "ready": ready,
        "models": list(getattr(drv, "MODELS", ())),
        "efforts": list(getattr(drv, "EFFORTS", ())),
        "model_efforts": model_efforts,
        "default_jobs": getattr(drv, "DEFAULT_JOBS", {}),
        "weights": getattr(drv, "WEIGHTS", None),
        "instruction_files": list(getattr(drv, "INSTRUCTION_FILES", ())),
        "sources": dict(getattr(drv, "SOURCES", {})),
        "local_models": local,
        "guide_checked": guide_checked(guide_file),
    }


def project_ai_tool(checkout):
    if not checkout:
        return None
    try:
        profile, source, _problem = profilestore.in_force(checkout)
    except RuntimeError:
        return None
    ai = profile.get("ai_tool") or {}
    return {
        "checkout": checkout,
        "source": source,
        "driver": ai.get("driver"),
        "also_install": ai.get("also_install") or [],
        "jobs": ai.get("jobs") or {},
        "stages": ai.get("stages"),
    }


def cmd_tools(args):
    available = shipped("ai_tool")
    if args.tool:
        if args.tool not in available:
            fail("Zuuba has no driver for an AI tool named %s (it ships: %s)" % (args.tool, ", ".join(available)), 2)
        names = [args.tool]
    else:
        names = available
    checkout = os.path.realpath(args.checkout) if args.checkout else primary_checkout(os.getcwd())
    out({
        "ok": True,
        "zuuba_root": ROOT,
        "tools": {name: inspect_driver(name) for name in names},
        "project_profile": project_ai_tool(checkout),
    })
