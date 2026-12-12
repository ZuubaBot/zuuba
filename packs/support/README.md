# Support pack

**The slot:** how a product's customers ask for help, and where Zuuba's on-call hat reads what they wrote.

**The supported choice:** a ticket system inside the product itself, built from `spec.md`. It is a spec and nothing more. Zuuba ships no code for it; workers build it in the user's project. A project may choose another system instead.

## Using the spec

1. **The architect proposes it** to a project that has no support channel, and says what else is on offer. The user chooses.
2. **The spec becomes the project's own.** An order to build it goes through the product manager's hat like any other. The project's product spec starts from `spec.md` and settles what `spec.md` leaves open ("Choices the project makes"): its own words, roles, limits and notices.
3. **Workers build it** in the user's project, through the same review, QA and release as any change. "How to tell it works" in the spec is the list QA signs off against.
4. **The profile says where tickets are read from** once it is live. From then on the on-call hat reads them at each triage and routes each one (`hats/zuuba/on-call.md`, "Support tickets").

## Choosing another system

A project that already has a support system, or wants a different one, keeps it. For Zuuba to read its tickets:

1. **Check it against "What Zuuba needs in order to read tickets"** in `spec.md`. A system that cannot say who is waiting, or cannot be read without changing anything, cannot be routed safely: say so to the user before going further.
2. **Write a reader for it** from its current documentation: how to list the tickets opened or changed since a moment, with access that can only read.
3. **Name it in the profile,** as the place tickets are read from.

## Not here yet

- The reader for a system built from `spec.md`. It is written when a project first runs on one.
- Readers for other support systems.
