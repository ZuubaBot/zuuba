"""checkqueue: take one place in this machine's queue for runs of the checks.

Several sessions share one machine, each in its own worktree. Started
together, their runs of the checks fight over memory and every one of them
gets slower. The queue caps how many run at once (the machine's check_slots)
and starts the rest in the order they arrived. capacity.check_queue reads the
same files to say how busy it is.

A place is an exclusive lock on one of slot-1..slot-N in the queue's folder,
held by this process while the run lasts. The system drops the lock when the
process dies, however it dies, so a killed run never leaves a place held. The
lock is never handed to the command: a test runner that outlives its parent
would otherwise hold the place until someone killed it.

Each waiting run holds a lock on a ticket of its own in queue/, named by its
arrival time. Only the oldest live ticket may take a free place. A ticket
whose lock can be taken belongs to a waiter that died, and is removed.

Never a deadlock and never a refusal: a wait longer than the limit runs
anyway, and any failure of the queue itself runs without a place. Both say so.
"""

import errno
import fcntl
import os
import time

POLL_S = 0.2
# Set for whatever a run starts (ZUUBA_CHECK_SLOT), so checks started from
# inside a place never queue a second time: they are part of that place's work.
INSIDE = "ZUUBA_CHECK_SLOT"


def try_lock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES):
            return False
        raise


def holders(slot_dir, slots):
    """One line for each place held right now, from what its holder wrote
    into it. A free place's file still carries its last holder, so each is
    probed."""
    lines = []
    for i in range(1, slots + 1):
        try:
            fd = os.open(os.path.join(slot_dir, "slot-%d" % i), os.O_RDONLY)
        except OSError:
            continue
        try:
            if try_lock(fd):
                continue   # free: the lock drops when fd closes
            info = os.read(fd, 4096).decode("utf-8", "replace").strip()
        finally:
            os.close(fd)
        if info:
            lines.append("place %d: %s" % (i, info))
    return lines


class Queue:
    def __init__(self, slot_dir, slots):
        self.slot_dir, self.slots = slot_dir, slots
        self.queue_dir = os.path.join(slot_dir, "queue")
        os.makedirs(self.queue_dir, exist_ok=True)
        self.ticket_fd = self.ticket_path = self.slot_fd = None

    def join(self):
        # Locked BEFORE it is visible under its queue name, so no other waiter
        # ever sees it unlocked and takes it for a dead one.
        name = "%020d-%d" % (time.time_ns(), os.getpid())
        tmp = os.path.join(self.queue_dir, ".new-" + name)
        fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        final = os.path.join(self.queue_dir, name)
        os.rename(tmp, final)
        self.ticket_fd, self.ticket_path = fd, final

    def leave(self):
        if self.ticket_fd is None:
            return
        try:
            os.unlink(self.ticket_path)
        except OSError:
            pass
        os.close(self.ticket_fd)
        self.ticket_fd = None

    def ahead(self):
        """Live tickets older than ours. Dead ones are removed on the way."""
        mine, count = os.path.basename(self.ticket_path), 0
        for name in sorted(os.listdir(self.queue_dir)):
            if name.startswith(".") or name >= mine:
                continue
            path = os.path.join(self.queue_dir, name)
            try:
                fd = os.open(path, os.O_RDONLY)
            except OSError:
                continue   # its owner just left
            try:
                if try_lock(fd):
                    try:
                        os.unlink(path)   # nobody holds it: a waiter that died
                    except OSError:
                        pass
                else:
                    count += 1
            finally:
                os.close(fd)
        return count

    def take_free(self, label):
        for i in range(1, self.slots + 1):
            fd = os.open(os.path.join(self.slot_dir, "slot-%d" % i), os.O_RDWR | os.O_CREAT, 0o644)
            if try_lock(fd):
                os.ftruncate(fd, 0)
                os.write(fd, label.encode("utf-8", "replace"))
                self.slot_fd = fd
                return i
            os.close(fd)
        return None

    def release(self):
        if self.slot_fd is not None:
            os.close(self.slot_fd)
            self.slot_fd = None


def take(slot_dir, slots, label, max_wait_s, say):
    """Wait for a place and take it. Returns (queue, answer): `queue` holds
    the place until its release() (None when no place is held), and `answer`
    is {"place", "waited_s", "note"} for the caller to report. `say` is told
    once when this run has to wait."""
    if slots <= 0:
        return None, {"place": None, "waited_s": 0, "note": "this machine's queue is off"}
    if os.environ.get("ZUUBA_CHECK_SLOT"):
        return None, {"place": None, "waited_s": 0, "note": "started from inside a run that holds a place"}
    try:
        q = Queue(slot_dir, slots)
        q.join()
    except OSError as e:
        return None, {"place": None, "waited_s": 0, "note": "the queue could not be used (%s): ran without a place" % e}
    start, told, place, note = time.monotonic(), False, None, None
    try:
        while True:
            ahead = q.ahead()
            if ahead == 0:
                place = q.take_free(label)
                if place is not None:
                    break
            waited = time.monotonic() - start
            if waited >= max_wait_s:
                note = "waited %ds for a place in the queue: ran anyway" % waited
                break
            if not told:
                say("waiting for one of %d places in the check queue (%d ahead in line)" % (slots, ahead))
                for line in holders(slot_dir, slots):
                    say("  " + line)
                told = True
            time.sleep(POLL_S)
    except OSError as e:
        place, note = None, "the queue failed (%s): ran without a place" % e
    finally:
        q.leave()
    return (q if place is not None else None), {"place": place, "waited_s": round(time.monotonic() - start), "note": note}
