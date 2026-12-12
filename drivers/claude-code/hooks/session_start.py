#!/usr/bin/env python3
"""session_start: Claude Code's SessionStart hook.

A thin layer over one of Zuuba's guards (guards/README.md). When a session
starts it sets `zuuba worktrees clean` going in the background, at most once a
day, so finished worktrees do not pile up on a machine where nobody pulls. The
rule for what goes is the guard's, not this file's.

It never waits for the cleanup and prints nothing: what a SessionStart hook
prints is added to the session's context. Fails open: any error starts the
session as if this hook were not there.
"""

import os
import subprocess
import sys

ZUUBA = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", "bin", "zuuba")


def main():
    try:
        subprocess.Popen([sys.executable, ZUUBA, "worktrees", "clean", "--if-older-than", "1440"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


if __name__ == "__main__":
    main()
