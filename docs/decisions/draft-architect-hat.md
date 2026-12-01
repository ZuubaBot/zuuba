# Draft (architect stream): the architect hat

Drafted 2026-11-30, in step 6 of `docs/founding.md`. Not yet confirmed by the owner. This hat is new judgement, not an extraction: the owner corrects it before it is trusted.

## Decision

1. **The architect is one more hat of the manager,** `hats/zuuba/architect.md`. The manager puts it on at setup of a new project, when the user asks what to use for something, when an order needs a service the project does not have, and when the health ladder calls for a change.
2. **The hat is a way of deciding, not a list of picks.** For each of eight areas (where it runs, the database, caching, the shape of the system, the network, email, payments, the support channel) it says what to ask first, what makes one kind of answer fit and another not, what it costs to get wrong, and what is written down. It names kinds of service, never a provider.
3. **Providers are compared on the day the question comes up,** by a research worker reading each candidate's own current documentation and pricing. The hat holds no price, no limit and no provider's name. Every claim in a comparison carries the page it came from and the date it was read, and a comparison older than a month is read again before the user decides.
4. **Six questions come before any area:** who the customers are and where, how many in the next year, what an hour down and an hour of lost data cost, what is kept about people, what the user already has, and what they will pay each month. The hat asks only what the profile and the project do not already answer.
5. **A recommendation is one message:** the choice with one line of why, the monthly cost at the size expected, the runner-up and why it lost, and what cannot be undone. The user answers by naming the choice. A bare yes chooses nothing.
6. **The architect never spends and never sets up.** The user opens every account and enters every card. Workers build or connect what was chosen. The go-live pack sets up only stacks Zuuba has been run on; the recommendation says when a choice will be set up by hand instead, and that is a cost in the comparison, never a reason to hide the better fit.
7. **Every choice is written in three places, as one change:** a decision record in the user's project (one file each, in a folder the profile names), the profile's `cloud` or `services` section, and the project's system map.
8. **On a project that is already running, what is chosen is a fact.** The architect records it and recommends a change only when the user asks or the health ladder calls for one. When a change is on the table, staying is always one of the options and the cost of moving is part of the price.
9. **The default support channel is the support system spec Zuuba ships** (`packs/support/`). The hat says when another system fits better.
10. **The hat gives the order services are set up in:** whatever has a waiting time first, then a warning on the bill, the secret store, the private network and database, the app, releases, logs and errors, then email, payments and support, and last a restore done as a test.

## Why

- **No providers and no prices in the hat.** They change faster than the hat will. A model's memory of a price is out of date and stated with confidence, which is the worst combination for a founder who cannot check it. Reading on the day keeps "verify, never recall" true for the user's money.
- **Kinds, not picks.** A founder is helped by knowing why a platform fits them and a large cloud does not. That reasoning outlives any provider.
- **The questions first.** Almost every wrong choice of infrastructure comes from answering a question nobody asked: building for a size, a region or a rule the product does not have.
- **A named choice, not a bare yes.** A recommendation commits the user's money for months. The one-word shortcut that is fine for an ordinary decision is not fine here.
- **Three places.** The decision record teaches and is where the why lives. The profile is what the engine and the hats read. The system map is what a worker reads before touching the system. One change keeps the three from drifting apart.
- **The order of setup** comes from what had to exist before what when a real stack was built: the steps with a waiting time decided the calendar, and everything billed by the hour was a cost before it was a use.

## Verified before designing

The hat names no provider. Three of its warnings say what a provider "can" do, and each was read in one large cloud's own current documentation and pricing pages on 2026-11-30, to confirm that it is true of at least one:

- A managed database that can be encrypted only when it is created, not afterwards.
- An exit to the internet for private parts that is charged for every hour it exists, whatever passes through it.
- Public addresses charged by the hour whether or not they are in use.

The standards the hat names in brackets (SPF, DKIM and DMARC for email; PCI DSS for cards) are named as standards, not as any provider's feature.

## Left to later steps

- **The go-live pack:** which stacks Zuuba sets up, and how the manager reads that list. Until it exists, every choice is set up by hand.
- **A playbook for the comparison.** Today the research worker gets a brief written from the hat. If the brief proves long or uneven, it becomes a playbook routed in the profile.
- **Areas the founding list does not name.** Signing in, file storage, background jobs and secrets are touched under "the shape of the system" in a line each. Whether any deserves an area of its own is the owner's call.
- **Reading support requests.** Where the on-call hat reads them from is settled with the support spec and the monitoring pack.
