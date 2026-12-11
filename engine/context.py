"""context: which project this is, on which machine, and what its profile says.

Every command starts here. Nothing else in the engine reads a setting from the
environment that a profile could hold, and nothing else loads a driver.

How the project is found, first match wins:
  --checkout PATH / ZUUBA_CHECKOUT   the project's main checkout
  --project NAME / ZUUBA_HOME        Zuuba's state folder on this machine,
                                     whose machine file says where the checkout is
  the working directory              inside the checkout, or any worktree of it
"""

import importlib.util
import os
import re

import profilestore
from base import read_json, sh, write_json
from profilestore import ROOT, profile_check

# Every kind of job a profile can give a model, and the one a kind takes when
# the profile leaves it out.
JOBS = ("manager", "plan", "build", "build_small", "build_hard", "review", "procedure", "log_reading", "relay",
        "research", "fix")
JOB_FALLBACK = {"plan": "build", "review": "build", "research": "build", "relay": "procedure",
                "build_small": "build", "build_hard": "build", "fix": "build"}
# In staged mode, the stage whose tool, model and effort each kind of job runs on.
STAGE_OF = {"plan": "plan", "research": "plan", "build": "build", "build_small": "build", "build_hard": "build",
            "review": "review", "fix": "review"}


# What a driver of each kind must provide. What each function must do is in
# drivers/README.md.
INTERFACE = {
    "ai_tool": ("sessions", "start", "resume", "stop", "evaluate", "asking", "final_message", "is_quota_error", "spend",
                "playbook_prompt", "watch_hint", "channel",
                # what a machine needs before a session there can be Zuuba's (up.py)
                "ready", "ensure_worker_ready", "update", "install_skills", "install_hooks",
                "project_skills", "project_shell_hooks", "sync_project_skills", "sync_project_hooks",
                "prepare_channel", "link_machines"),
    "chat_channel": ("pair", "owner", "ensure_access", "notify", "send",
                     "secret_status", "save_secret", "instructions", "shared_key"),
    "machine": ("free_memory_percent", "idle_seconds", "keep_awake", "python_for_jobs", "install_job",
                "this_machine", "job_status", "run_job", "put_on_path", "install_program", "trust_roots"),
}


def load_driver(name, kind):
    path = os.path.join(ROOT, "drivers", name, "driver.py")
    if not os.path.isfile(path):
        raise RuntimeError("there is no driver for %s (expected %s)" % (name, path))
    spec = importlib.util.spec_from_file_location("zuuba_driver_" + re.sub(r"[^a-z0-9]", "_", name), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    missing = [f for f in INTERFACE[kind] if not callable(getattr(module, f, None))]
    if missing:
        raise RuntimeError("the %s driver does not provide: %s" % (name, ", ".join(missing)))
    return module


def shipped(kind):
    """The names of the drivers of one kind that Zuuba ships: every folder in
    drivers/ whose driver provides what that kind must."""
    found = []
    folder = os.path.join(ROOT, "drivers")
    for name in sorted(os.listdir(folder)):
        if os.path.isfile(os.path.join(folder, name, "driver.py")):
            try:
                load_driver(name, kind)
            except RuntimeError:
                continue
            found.append(name)
    return found


def primary_checkout(cwd):
    """The project's main checkout, from inside it or any worktree of it:
    the parent of git's common directory. None outside a repository."""
    # Not --path-format=absolute: older gits echo it back as output. The plain
    # form is relative to the -C directory.
    p = sh(["git", "-C", cwd, "rev-parse", "--git-common-dir"], check=False)
    if p.returncode != 0 or not p.stdout.strip():
        return None
    return os.path.dirname(os.path.realpath(os.path.join(cwd, p.stdout.strip())))


class Context:
    def __init__(self, checkout=None, project=None, need_machine=True, leave_no_trace=False):
        """`leave_no_trace` is for a run that must change nothing at all: the
        state folder is not made and the profile read is not remembered."""
        checkout = checkout or os.environ.get("ZUUBA_CHECKOUT")
        project = project or os.environ.get("ZUUBA_PROJECT")
        home = profilestore.home_for(project)
        machine = read_json(os.path.join(home, "machine.json")) if home else {}
        if checkout:
            checkout = os.path.realpath(checkout)
        elif machine.get("checkout"):
            checkout = os.path.realpath(machine["checkout"])
        elif home and need_machine:
            raise RuntimeError("this machine is not set up for the project yet (no machine file in %s): run install "
                               "from the project's checkout" % home)
        else:
            checkout = primary_checkout(os.getcwd())
            if not checkout:
                raise RuntimeError("run this inside the project's checkout, or name the project with --project")
        self.checkout = checkout
        self.profile, self.profile_source, self.profile_problem = profilestore.in_force(checkout, home)
        self.slug = self.profile["project"]["slug"]
        self.home = home or profilestore.home_for(self.slug)
        if not leave_no_trace:
            os.makedirs(self.home, exist_ok=True)
            if self.profile_source != "last valid copy":
                profilestore.remember(self.home, self.profile)

        self.machine = read_json(os.path.join(self.home, "machine.json"))
        self.name = None
        self.entry = None
        if self.machine:
            errors = profile_check.check_machine(self.machine, self.profile)
            if errors:
                raise RuntimeError("%s is not right: %s" % (os.path.join(self.home, "machine.json"), "; ".join(errors)))
            if os.path.realpath(self.machine["checkout"]) != self.checkout:
                raise RuntimeError("this machine's file says the project is checked out at %s, not %s"
                                   % (self.machine["checkout"], self.checkout))
            self.name = self.machine["name"]
            self.entry = next(m for m in self.profile["machines"]["list"] if m["name"] == self.name)
        elif need_machine:
            raise RuntimeError("this machine is not set up for %s yet (no machine file in %s): run install"
                               % (self.profile["project"]["name"], self.home))

        machines = self.profile["machines"]
        self.role = "main" if self.name == machines["in_charge"] else "standby"
        self.stale_s = machines["takeover_minutes"] * 60
        self.main = self.profile["code_home"]["main_branch"]
        self.channel = self.profile["reach"]["channel"]
        self.manager = "zuuba-%s" % self.slug
        self.relay_prefix = "zuuba-%s-relay-" % self.slug
        self.worker_re = re.compile(r"^%s-w-[a-z0-9][a-z0-9-]{0,40}$" % re.escape(self.slug))
        self.watch_job = "zuuba.%s.watch" % self.slug
        self.merge_tree = os.path.realpath(os.path.join(checkout, self.profile["code_home"]["merge"]["batch_worktree"]))
        self._drivers = {}

    # --- drivers: the only doors to the AI tool, the chat channel, the machine ---

    def _driver(self, name, kind):
        key = (kind, name)
        if key not in self._drivers:
            self._drivers[key] = load_driver(name, kind)
        return self._drivers[key]

    @property
    def ai(self):
        return self._driver(self.profile["ai_tool"]["driver"], "ai_tool")

    def driver(self, name=None):
        """Load an AI tool driver by name (defaults to the project's primary)."""
        return self._driver(name or self.profile["ai_tool"]["driver"], "ai_tool")

    def job_driver_name(self, kind):
        """Which AI tool driver runs this kind of job."""
        return self.job(kind).get("driver") or self.profile["ai_tool"]["driver"]

    def job_driver(self, kind):
        return self.driver(self.job_driver_name(kind))

    def ai_driver_names(self):
        """Every AI tool driver active for this project: primary first, then any
        driver referenced by a job override, active stages, `fallback`,
        `also_install`, or a recorded worker session on this machine,
        deduplicated."""
        primary = self.profile["ai_tool"]["driver"]
        names = [primary]
        for job in (self.profile["ai_tool"].get("jobs") or {}).values():
            d = job.get("driver") if isinstance(job, dict) else None
            if d and d not in names:
                names.append(d)
        for d in self.stage_drivers():
            if d not in names:
                names.append(d)
        for key in ("fallback", "also_install"):
            for d in self.profile["ai_tool"].get(key) or ():
                if d and d not in names:
                    names.append(d)
        for entry in read_json(self.path("workers.json")).values():
            d = entry.get("driver") if isinstance(entry, dict) else None
            if d and d not in names:
                names.append(d)
        return names

    def ai_drivers(self):
        return [(name, self.driver(name)) for name in self.ai_driver_names()]

    def all_sessions(self):
        """Every session across all AI tool drivers active for this project,
        each tagged with the driver that owns it."""
        found = []
        primary = self.profile["ai_tool"]["driver"]
        for name, drv in self.ai_drivers():
            try:
                rows = drv.sessions()
            except RuntimeError:
                if name == primary:
                    raise
                continue
            for row in rows:
                found.append(dict(row, driver=name))
        return found

    @property
    def chat(self):
        return self._driver(self.channel, "chat_channel")

    @property
    def mach(self):
        return self._driver(self.entry["type"], "machine")

    @property
    def chat_dir(self):
        """Where the AI tool's bridge keeps this channel's state."""
        return self.ai.channel(self.channel)["state_dir"]

    # --- names -------------------------------------------------------------------

    def relay(self, machine=None):
        return self.relay_prefix + (machine or self.name)

    def ours(self, name):
        """Is a session by this name one Zuuba runs for this project?"""
        return bool(name) and (name == self.manager or name.startswith(self.manager + "-inbox-") or name.startswith(self.relay_prefix)
                               or bool(self.worker_re.match(name)))

    def stages(self):
        return self.profile["ai_tool"].get("stages") or {}

    def staged(self):
        return bool(self.stages().get("on"))

    def stage_setting(self, kind):
        if not self.staged() or kind not in STAGE_OF:
            return None, None
        stage_name = STAGE_OF[kind]
        stage = self.stages().get(stage_name)
        if not isinstance(stage, dict):
            return None, None
        if kind == "build_hard" and isinstance(stage.get("hard"), dict):
            return "stages.build.hard", stage["hard"]
        return "stages." + stage_name, stage

    def stage_drivers(self):
        if not self.staged():
            return []
        st = self.stages()
        names = []
        for key in ("plan", "build", "review"):
            entry = st.get(key)
            if not isinstance(entry, dict):
                continue
            d = entry.get("driver")
            if d and d not in names:
                names.append(d)
            if key == "build":
                hard = entry.get("hard")
                hd = hard.get("driver") if isinstance(hard, dict) else None
                if hd and hd not in names:
                    names.append(hd)
        return names

    def stages_summary(self):
        st = self.stages()
        return {"on": self.staged(), "plan": st.get("plan"), "build": st.get("build"), "review": st.get("review")}

    def job(self, kind):
        _where, stage = self.stage_setting(kind)
        if stage is not None:
            return {"driver": stage["driver"], "model": stage["model"], "effort": stage.get("effort")}
        jobs = self.profile["ai_tool"]["jobs"]
        return jobs.get(kind) or jobs[JOB_FALLBACK[kind]]

    def job_source(self, kind):
        where, _stage = self.stage_setting(kind)
        if where is not None:
            return where
        jobs = self.profile["ai_tool"]["jobs"]
        return ("jobs." + kind) if jobs.get(kind) else ("jobs." + JOB_FALLBACK[kind])

    def jobs(self):
        """The model, effort and advisor each kind of job runs on, the
        profile's fallbacks and active stages already taken: what a session
        starting a helper gives it. Each row also names `resolved_driver` and
        `source`."""
        out_jobs = {}
        for kind in JOBS:
            job = self.job(kind)
            row = {"model": job["model"], "effort": job.get("effort"), "advisor": job.get("advisor"),
                   "resolved_driver": self.job_driver_name(kind), "source": self.job_source(kind)}
            if job.get("driver"):
                row["driver"] = job["driver"]
            out_jobs[kind] = row
        return out_jobs

    def tool_guide(self, driver_name=None):
        """The page that says how the manager does things in the project's AI tool."""
        return os.path.join(ROOT, "drivers", driver_name or self.profile["ai_tool"]["driver"], "guide.md")

    def rulebooks(self):
        """Where each rulebook in force is, and each of the project's additions:
        full paths, so a session can read them from any folder."""
        books = self.profile["rulebooks"]
        found = {}
        for book in ("workflow", "testing"):
            chosen = books[book]
            found[book] = (os.path.join(ROOT, "rulebooks", book + ".md") if chosen == "default"
                           else os.path.join(self.checkout, chosen))
            added = (books.get("additions") or {}).get(book)
            if added:
                found[book + "_additions"] = os.path.join(self.checkout, added)
        return found

    def check_slot_dir(self):
        return os.environ.get("ZUUBA_CHECK_SLOT_DIR") or "/tmp/zuuba-%s-check-slots" % self.slug

    # --- this machine's own state ------------------------------------------------

    def path(self, *parts):
        return os.path.join(self.home, *parts)

    def state(self):
        return read_json(self.path("state.json"))

    def save_state(self, state):
        write_json(self.path("state.json"), state)

    def answer(self, obj):
        """Every answer says so when the profile in force is not the one that
        should be."""
        if self.profile_problem:
            obj = dict(obj, profile_problem=self.profile_problem)
        return obj
