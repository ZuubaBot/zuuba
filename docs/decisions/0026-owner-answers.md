# 0026: The owner's answers on five judgement calls

Decided by the owner 2026-11-30, after the first wave of streams reported. Each answer settles a call a stream had made on its own.

## Decision

1. **Zuuba's own guards count on the health ladder.** The code review and automated checks rungs are met by a rule on the code host, or by Zuuba's guards in place in the machine's checkout. When it is the guards, the answer says so, and that a change made where they are not installed is not stopped. (Changes `0019-health-ladder.md`, which counted only the code host.)
2. **A scheduled read may add harmless noise to the known signatures without asking.** Under the manager, a new signature that is harmless on its face is added to the baseline by a small change, marked as not yet seen by a person, and listed in the report. (Changes `0010-readers.md`, item 7, which let nothing in without the user.)
3. **A worker may sign in to the live product only as an account the profile lists** (`monitoring.sign_in_accounts`). Any other account needs the user's word each time. The list starts empty.
4. **A recorded review covers exactly the commit it was made on.** Any new commit, even one that only brings the change up to date, needs the verdict recorded again. (Confirms `0021-review-record.md`.)
5. **A cost cut takes two words from the user:** one to approve the cut, one to put it live. Its release is always proposed, whatever releasing has earned. (Changes `0015-cost-controller.md`, which released it under the ordinary rules.)

## Why

- **Guards count.** A project on a plan whose code host cannot enforce a rule still holds the line through its own guards. A check that reports "missing" for ever about something the project does stops being read.
- **Noise added without asking.** The owner runs it this way today and wants quiet reports. The risk, a real fault filed as noise, is narrowed three ways: the test for "harmless" is strict and never passes anything on a subject the user always wants to see; each such entry says no person has seen it; and the report lists it the day it is added.
- **Listed accounts.** Seeing a fault as a customer sees it is often the fastest way to the cause, and a demo account is safe to use. A real customer's account is their data. A list that starts empty makes a new project safe by default.
- **Exactly the commit reviewed.** Nothing unreviewed can hide behind an old approval, and the rule needs no judgement about whether two versions are "the same".
- **Two words for a cut.** A cut changes what runs in production and can slow or break it. It is money and production at once.

## Decided by the integrator, for the owner to overrule

- **Every change on a risk path gets a reviewer of its own,** including one that only adds. The first project's old hook let additions to some files through. The stricter rule needs no way to say "only with deletions" in the profile.
- **A sign-off takes one full run of the checks under the manager too.** A sign-off resting on the quick checks alone has nothing behind it.
- **A push straight to the main branch is measured with the review sizes,** not with a looser pair of numbers of its own.
