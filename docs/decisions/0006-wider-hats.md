# 0006: What each hat covers, widened

Decided by the owner 2026-11-30, from what the owner does by hand today across their own sessions.

## Decision

1. **Product manager** also analyses the competition and writes the product spec for an idea that is approved.
2. **Architect** also covers the network (load balancing, addresses, the domain and any forwarding), sending and receiving email, taking payments, and how customers ask for help. It compares providers and asks the user before choosing anything that costs money.
3. **Engineering manager** picks the model and the effort that fit each task. It starts from the answers the user gave at setup and assesses each task against them.
4. **Engineering manager** takes every change through the whole workflow: the checks, review, QA, then one set of checks over the batch that merges. The QA playbook and the workflow rulebook ship with Zuuba.
5. **The production bug loop ships with Zuuba** as a playbook: reproduce the fault, find the cause, fix it, prove the fix. On call sends faults to it.
6. **On call also reads support tickets,** on a schedule, and routes each one as it routes an error.
7. **A new hat, the data analyst,** reads how the product is used, says where people get stuck or drop off, and proposes improvements for the product manager to vet.
8. **Engineering manager runs work in parallel to finish sooner:** independent tasks at the same time, as many as each machine can take, across every machine. Tasks that touch the same files run one after the other. The engine already holds the limits (workers per machine, free memory, the daily budget); the manager's part is to split work so that it can run side by side.
9. **Zuuba ships a spec for a support ticket system,** as the default the architect proposes to a project that has no support channel. It is a spec and nothing more: workers build it inside the user's project, and a project may choose another system instead.

## What this does not change

- **Zuuba never writes product code, and ships none.** The architect recommends a support channel, a payment provider or an email service; workers build or connect what the user chooses. The support system the owner built for their own product does not ship; what ships is a spec written from that experience (owner's decision, 2026-11-30).
- **Advise broadly, automate narrowly.** Setting up what the architect recommended (load balancers, addresses, the domain, email) is the go-live pack, for the one stack Zuuba has been run on.
- **Money always needs the user.** A payment provider, or any paid service, is the user's choice.

## Why

- These are things the owner already does, session by session, on a live product. A founder with less experience would not know to do them, which is who Zuuba is for.
- Support tickets and usage are the two signals from real customers that errors do not carry: what people cannot do, and what they do not use.
- A stronger model than a task needs wastes the AI budget; a weaker one costs review rounds. The manager is the one who sees each task, so the manager is the one to choose.

## Left to later steps

- **How the manager chooses a model.** Today the profile names one model per kind of job. Step 3 decides how a task's size and risk move that choice, within limits the user sets. Whether an AI tool can pair a cheaper model with a stronger advisor is read from that tool's current documentation then, never recalled. (Settled in `0008-hats.md`.)
- **The profile's settings for each addition** (where tickets are read from, when usage is reviewed, the chosen services) are added to the format when the hat that reads them is built, so that each has a proven default.
- **When.** Product manager and engineering manager: step 3. The product spec, QA and production bug loop playbooks: step 4. Architect: step 6. Data analyst, reading support tickets, the support system spec, and setting up infrastructure: after that, with the monitoring and go-live packs.
