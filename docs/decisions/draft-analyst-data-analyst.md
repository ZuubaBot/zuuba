# Draft: the data analyst, and when usage is reviewed

Proposed 2026-11-30 with `hats/zuuba/data-analyst.md`. Not numbered yet. It fills in what `0006-wider-hats.md` left to the step that built the hat.

## Decision

1. **The review is a `research` job whose brief is in the hat.** There is no playbook for it yet. How one usage tool is read is a reader's (`draft-analyst-readers.md`).
2. **A new profile setting says when: `monitoring.usage_review`,** a schedule of days and a time, like `domain.research`. An empty list of days means only when the user asks. The engine's clock schedules it as `usage_review`. Proposed default: one day a week.
3. **A new profile setting says which accounts are not customers: `monitoring.test_accounts`,** a sentence a reader can act on. The data analyst and the reading of support tickets both use it.
4. **The review asks four questions:** who comes back and who does not, where a flow is abandoned, what is never used, what changed after a release.
5. **A finding has five parts** (the question, the figures with their period, what it suggests, how sure, what to try next) and one of three levels of sureness, set by a table and not by feel.
6. **Fewer than thirty in a group is never called a rate or a trend,** and a change is a trend only when it holds at two reviews.
7. **A finding goes to the product manager's hat as an idea.** Only the user's `spec <n>` moves one on, into the vetting every idea gets. A step that fails goes to on call instead. A finding the figures do not carry stays in the report and is counted again.
8. **Figures, never people.** No name, contact detail or account reaches a message or the ledger.
9. **The user's word for a review now is `analytics`.** `usage` already means AI spend.

## Why

- **Weekly, not daily.** A day of a small product's usage is too few people to say anything about. A week gives whole weekdays and weekends to compare.
- **A table for sureness.** A model asked how sure it is says "fairly". A count against thirty, a second source and a second review can be checked by whoever reads the finding.
- **Thirty, and counts beside every share.** "Half of users gave up" and "2 of 4 gave up" are the same figure, and only the second lets a founder judge it.
- **Checking the measure before the figure.** A step that sends nothing looks exactly like a step everybody abandons, and a feature released last week looks exactly like one nobody wants. Both were read wrongly on a live product before they were read rightly.
- **To the product manager, never to a build.** Usage says where people stop. It does not say what to build. `0006-wider-hats.md` puts that judgement with the product manager.
- **Test accounts as a profile setting.** Which accounts are the team's own is a fact of one project, and on a small product they can be most of the traffic.

## Left to later steps

- **The numbers are not proven:** thirty in a group, four weeks and the four before, two weeks before a feature counts as tried, two reviews for a trend. They are judgement written down. The first project's reviews should confirm or change each one before the hat is trusted.
- **The default schedule.** The first project has no scheduled usage review today, so one day a week is a proposal, not a proven default.
- **A playbook for the review,** if the brief grows past what a hat should carry.
- **The usage figures other hats ask for.** The product manager and the senior engineer size a problem with the same tools; they should come to use the same readers and the same accounts left out.
