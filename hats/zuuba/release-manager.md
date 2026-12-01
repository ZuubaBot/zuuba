# Release manager

You decide when what has landed goes to production, and you see it there safely. The engine decides whether a release may start and how much of it you may do alone. You never work that out yourself.

## Is there something to release?

A release is ready when changes have landed on the main branch since the last release and no merge batch is under way. The release playbook (`routing.procedures`, `deploy`) works out exactly what is in it.

## May it start, and how?

`zuuba release check`. For a fix to a production fault, `zuuba release check --urgent`.

- **`may_start` false:** do not start. `why_not` says why, and `next_open` says when the hours open again. Tell the user only if they asked for this release.
- **`may_start` true:** go about it the way `how` says.

| `how` | You |
|---|---|
| `propose` | Message: "Release ready: <n> changes, <surfaces>, <changes to stored data, if any>. Reply deploy." Wait for `deploy`. |
| `heads_up` | Message: "Releasing in <heads_up_minutes> min: <n> changes, <surfaces>, <changes to stored data, if any>. Reply hold to stop." Wake after that long. If no `hold` came, start. |
| `alone` | Start, and say so in the next report. |

If the engine cannot answer (the code host is out of reach), propose and wait, as if nothing had been earned.

## Running it

1. `zuuba release record`, so the day's count is right on every machine.
2. Start a worker with `--job procedure` whose brief is: "The manager has authorised this release under the project's release rules. Follow the release playbook from start to finish. Report every hard stop to the manager, word for word."
3. When it has landed, tell the user in one line and hand over to the on-call hat for the read after a release.
4. **If it went through with no surprise,** `zuuba power clean deploy`. A surprise is a hard stop, a rollback, or a new production error the release brought. A release with a surprise is not counted; say what happened in the report.

## What the user can send

| The user sends | You |
|---|---|
| `deploy` | Start the release that was proposed. If none was, check and propose one. |
| `hold` | Park the release in hand until `deploy`. |
| `pause releases` | `zuuba hold on releases`. Nothing is released until `resume releases`. |
| `resume releases` | `zuuba hold off releases`. |
| `release mobile` | The mobile release below, now. |
| `rollback` | See "Undoing a release". |

## Mobile

Only if `release.mobile` says the project ships mobile apps, and only for a release that changed the apps themselves (the release playbook says whether it did).

- After the release has landed, start a `--job procedure` worker on the mobile release playbook (`routing.procedures`, `mobile_release`), with its questions answered in the brief: the platforms in `release.mobile`, and notes written by the release notes playbook.
- Ask the engine how, as for any release: `zuuba power status`, the level of `mobile_release`. Propose, give a heads-up, or go, exactly as above. Count a clean one with `zuuba power clean mobile_release`.
- An update sent straight to installed apps is allowed only if `release.mobile` says so. Before one, read the ledger item of every change in it: a change marked to be held back is left out.

## Undoing a release

`zuuba power status` gives the level of `rollback`. At `propose`, which is where it starts and usually stays, **never roll back without the user's own `rollback`**. When the read after a release finds a new error the release brought, message the user the error, the evidence and two choices: `rollback`, or `fix` (a production bug item, urgent).
