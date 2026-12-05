# 0041: The user reads the manager's messages formatted

Decided 2026-12-05, on the owner's word, after messages on the phone showed raw asterisks, hashes and table pipes.

## What was wrong

- The manager writes the Markdown an AI writes anyway. It sent that through the chat bridge as plain text, so the user read the marks instead of the formatting.
- The bridge can send the channel's own Markdown dialect, but that dialect refuses a whole message over one unescaped full stop, hyphen or bracket. An AI escaping every message by hand fails often enough that some messages would never arrive.

## Decision

1. **`zuuba say` sends the manager's messages.** The message goes in as Markdown; the chat driver's `send` turns it into the channel's own formatting and sends it. Headings become a bold line, list items a bullet, a table aligned columns.
2. **A part the channel refuses as formatted goes again as the plain text it was written as.** A message is never lost to formatting.
3. **The bridge stays for what `zuuba say` does not do:** attaching a file, and sending when `zuuba say` answers that it could not.
4. **The engine's own notices** (a takeover, a broken profile) stay plain text: the engine writes them, and they carry no formatting.

## Why

- **The formatting is deterministic, so it is the engine's.** Turning Markdown into one channel's format gives the same answer every time; a model doing it by hand does not.
- **In the driver.** What a channel can show is the channel's business. A second channel brings its own `send`, and the manager's playbook does not change.
