# 0002: Watching the cloud bill is part of Zuuba

Decided by the owner 2026-11-30.

## Decision

1. **Zuuba watches what the infrastructure costs.** It is a seventh hat, the cost controller: it reads the cloud bill on a schedule, says what moved and why, and proposes what to cut.
2. **It proposes; it never acts.** Changing what runs in the cloud is money and production at once, so it always needs the user.
3. **A fixed limit is optional.** A project can have the bill watched with no monthly limit at all. The profile holds when the bill is read (`budget.cloud_bill.review`) and, only if the user wants one, a limit.

## Why

- The owner has no bill limit on the first project and watches the bill by hand, all the time. A founder with less experience would not know to look, and a cloud bill is where a small project gets hurt without warning.
- The founding principle "it never runs away with spend" already covered Zuuba's own AI spend. This extends it to the spend Zuuba's work causes.

## Left to later steps

- **The playbook that reads a bill**, its place in the profile's routing, and which rises are worth a message. They are written when the hat is built and run on the first project, so that the defaults are proven ones.
- **Which clouds.** Zuuba advises broadly and automates narrowly: the first reader is for the one cloud Zuuba has been run on.
