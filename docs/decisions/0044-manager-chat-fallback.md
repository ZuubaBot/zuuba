# 0044. Keep the paired owner's chat available during a manager quota outage

A project with a Claude Code manager and configured fallback providers can continue its private Telegram conversation when Claude reports a usage limit. The lease holder's watcher stops the native channel reader and tells the owner to resend any unanswered message. The original reader may already have acknowledged that message. Replaying it could perform an action twice.

The watcher takes text messages from the paired owner's enabled private chat. It runs one manager turn at a time using the configured provider order, manager settings, cooldowns and AI budget. Codex and the Antigravity CLI support these turns. The host sends the final answer as a reply to the original message. Subsequent turns on the same provider and lease term resume its conversation. A new provider recovers ongoing work from the project ledger. Attachments receive a request for text.

The lease records delivery identifiers and turn ownership. Claiming a request before launch lets another watcher recover a finished turn or report an uncertain outcome without repeating the order. Message text, responses, and channel credentials stay off the shared ref. Acknowledged reply parts are skipped on retry. Telegram cannot confirm whether it accepted a send whose connection dropped before the receipt arrived, so an ambiguous network failure can repeat a reply part.

When the primary cooldown ends, the watcher finishes pending work and confirms the inbox is drained before restoring the native reader. Running the usual Zuuba update installs the watcher that checks between scheduled renewals while the backup is active. The fallback handles incoming chat turns during the outage; the native manager resumes its normal scheduled work when it returns.

Changed by `0050-backup-probe-and-wake.md`: a probe decides when the primary is back, and the backup also runs scheduled wakes.
