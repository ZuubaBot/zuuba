# 0004: What the manager has earned, and the user's holds, live on the code host

Decided 2026-11-30, in step 2 of `docs/founding.md`. The owner chose for earned trust to follow the manager between machines.

## Decision

1. **How far each power has climbed is kept on the code host,** beside the lease, not in a file on one machine. So are the user's two holds: no new work, and no release without the user.
2. **A power climbs one level after the profile's number of clean runs,** never past the ceiling the profile sets for it. The manager reports a clean run; the engine does the counting and the climbing.
3. **A level can be set directly on the user's word,** up to the ceiling. Lowering a ceiling in the profile lowers the level at once.
4. **When the code host cannot be reached, the engine answers nothing** about powers or holds. The manager then proposes and waits, as if nothing had been earned.

## Why

- Before this, the count of clean releases and the "pause releases" switch were files on one machine. When another machine took over, the count started again from zero and a pause the user had ordered was forgotten.
- The lease already lives on the code host and moves only by compare-and-swap. The same mechanism gives every machine one answer with no new moving part.
- Counting in the engine, not in the manager's judgement: whether Zuuba may act alone must have the same answer every time.

## Kept as it was

Clean runs are counted in total, not in a row: a run with a surprise does not count and does not reset the count. Going back down is the user's call.
