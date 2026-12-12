# 0019: The health ladder

Drafted 2026-11-30, in step 6 of `docs/founding.md`. Not yet confirmed by the owner.

## Decision

1. **Where a project stands is the engine's answer; what to propose is the manager's.** `engine/health.py` reports each rung as met, not met or cannot tell, with the evidence. The judgement is one page beside the hats, `hats/zuuba/health-ladder.md`.
2. **The rungs and their order are the founding document's:** code review, tests, automated checks, deploy, monitoring, backups, caching, security.
3. **Evidence comes from three places only:** the profile in force, the files on the project's main branch as the machine last fetched it, and the rules the code host enforces on that branch. The health check changes nothing.
4. **What the program calls met:**

   | Rung | Met when |
   |---|---|
   | Code review | The code host takes changes to the main branch only through a pull request. |
   | Tests | Files that look like tests, by name or folder, are on the main branch. |
   | Automated checks | The code host requires at least one check to pass before the main branch takes a change. |
   | Deploy | The profile routes releasing to a playbook, and that playbook exists. |
   | Monitoring | Errors have a source, a playbook that reads them and times of day they are read. |
   | Backups | The profile names the record of a restore done as a test, and the record is on the main branch; or the product keeps no data. |
   | Caching | The profile names a cache, or says none with a decision record that exists. |
   | Security | The profile names the record of a security review, the record is on the main branch, and risk paths are set. |

5. **"Cannot tell" is its own answer, never rounded to missing.** The code host out of reach, a protected branch whose rules are shown only to an owner, or a profile that does not say what keeps the data: the manager settles each by looking or by asking before it proposes anything above that rung.
6. **Met means the thing exists, never that it is good.** The page lists, for each rung, what only judgement can tell.
7. **The manager proposes one rung at a time:** the lowest that is not met, as one ledger item, with one line of why in the founder's terms. "Not now" parks the item and the manager moves up, saying once what the skipped rung leaves open.
8. **Three dangers are raised out of turn:** customers' data with no backup, a secret in the repository, a database open to the internet.
9. **Backups and the security review are proven by a document in the project,** which the profile points at. The engine checks that it exists and says how long ago it last changed, from git. How old is too old is the manager's call.
10. **Caching is met by a decision either way.** "None" counts only with a decision record: the rung is that somebody measured, not that a cache was bought.

## Why

- **A page of its own, not a section of the architect hat.** The rungs belong to four hats: review and tests to the senior engineer, deploy to the release manager, monitoring to on call, the last three to the architect. The ladder is read at setup, at the morning report and on the user's word, which are not the moments the architect hat is read. A separate page keeps both small.
- **(Changed by `0026-owner-answers.md`: Zuuba's own guards count too.) A rule on the code host for the first and third rungs.** It is the one proof that holds whoever, or whatever tool, made the change. A habit, or a hook on one machine, is not.
- **File names for tests.** It is crude and it is the same answer every time. A project whose language keeps tests inside source files reads as missing, the page says so, and the manager looks before proposing.
- **A document for backups and security, not a date in the profile.** A date typed into a setting is a claim. A record in the repository is the thing itself, its age comes from git, and writing it is part of doing the work.
- **"Cannot tell" kept apart.** Telling a founder they have no code review because the host did not answer would be the kind of confident wrong answer that costs trust.
- **Out of turn.** The founding order is right for a project with nothing. A running project found with live data and no backup should hear that first, whatever else is missing.
- **Moving up after "not now".** A ladder that stops for ever at the first rung a founder declines reminds them of nothing.

## Verified before designing

Read from the code host's own REST documentation (docs.github.com, 2026-11-30):

- "Get rules for a branch" returns the active rules from rule sets that apply to a branch, each with a `type`; the types include `pull_request`, `required_status_checks` (whose parameters list each required check's `context`) and `workflows`.
- "Get a branch" returns `protected` and a `protection` object with `required_status_checks` (`contexts`, and `checks` each with a `context`).
- "Get branch protection" returns `required_pull_request_reviews` and `required_status_checks`; its listed answers are 200 and 404.
- "Get a repository" returns `security_and_analysis`, with a `status` of `enabled` or `disabled` for each feature, only to an admin of the repository or an owner or security manager of its organization.
- Protected branches are not offered on every plan for a private repository. The ladder's page tells the manager to have the host's current plans read, and states no plan.
- Anyone who can read a repository can see its active rule sets ("About rulesets").

## Not verified

- Which permission each of the first two endpoints needs: the documentation pages read do not say. If an account cannot read them, the two rungs answer "cannot tell".
- Whether `protected` in "Get a branch" is also true for a branch that only a rule set protects. Either way the answer is safe: such a branch is met through the rule set, or "cannot tell".
- The health check has not been run against a real repository on the code host, only against a stand-in that answers as the documentation describes.

## Left to later steps

- **The command.** The integrator wires `zuuba health` to `health.cmd_health`, and adds it to the commands a machine may run before it has a machine file.
- **Where the code host's paths live.** `health.py` asks the host four read-only questions through the merge module's own function. If every path to the code host should sit in the merge module, `health.host_rules` moves there unchanged.
- **A schedule of its own.** Today the ladder is read at setup, at the morning report when nothing from it is waiting, after a rung's work lands, and on `health`. A profile setting for how often is added only if that proves too much or too little.
- **Checks that run but are not required.** The third rung does not yet tell "nothing runs" from "something runs and nothing requires it". The proposal differs, and the manager finds out which when it proposes.
- **The first project's standing.** It is placed on the ladder in step 5, by running the health check there.
