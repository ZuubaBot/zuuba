#!/usr/bin/env python3
"""session_start: Antigravity's SessionStart hook.

A thin layer over one of Zuuba's guards (guards/README.md). Starts
`zuuba worktrees clean` in the background, at most once a day, never waiting,
and outputs an empty JSON object per Antigravity's hook contract. Fails open.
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
    print("{}")


if __name__ == "__main__":
    main()
