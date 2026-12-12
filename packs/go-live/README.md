# Go-live pack

**The pack:** putting a product in front of customers. Setting up what it runs on, releasing to it, and sending its mobile apps out.

This is "advise broadly, automate narrowly" (`docs/founding.md`). The architect's hat may recommend any cloud and any shape of system. This pack covers one architecture on one cloud: the one Zuuba has been run on. Anything else is set up by a worker from the provider's own current instructions, and the recommendation says so (`hats/zuuba/architect.md`, "Getting it built").

## Slots

| Slot | Supported choice | Where | State |
|---|---|---|---|
| Cloud setup | Amazon Web Services: a private network, a managed database, a cache, containers behind a load balancer, functions, file storage, the settings store, incoming mail, the domain's records and certificate, separate environments | `cloud/` | Written and tested against a stand-in. Never run against a real account |
| Release | How a server-side release is carried out on this stack: container services, a one-off task for stored data, functions, settings kept in the cloud's store; from a machine or through the code host | `release/` | Written and tested against stand-ins. Never run on a real account. |
| Mobile release | How the apps reach users: Expo's build, submission and update services, for the App Store and Google Play | `mobile/` | Written and tested against stand-ins. Never run on a real store. |

`cloud/README.md` is how a project uses the first slot. `cloud/rules.md` is why it is built the way it is.

The release and mobile halves read one configuration file in the project, `.zuuba/go-live.json`; cloud setup has a file of its own for each environment.

## What the smallest version costs to run

No amounts are given here: prices change, and the architect's comparison reads them on the day. What does not change is which things are charged while nobody uses the product.

**Charged every hour, whatever the traffic:**

- the database, with its disk and its backups by size;
- the load balancer, and one public address for each of its two zones;
- every running copy of a service, and a public address for each copy;
- the cache, if there is one;
- the way out of the private network, if there is one, with its fixed public address;
- the operator's door to the database, if it is kept.

**Charged by the month:** the domain's zone, and the stored secret that holds the database's password.

**Charged only by use:** file storage, logs, built images, functions, incoming mail.

**Not charged:** the network itself, its firewall groups and its door to file storage; roles; the certificate; the settings store; an empty cluster.

The smallest version that still serves customers is therefore one database, one load balancer and one copy of one service. Each of the other hourly lines is a choice in the configuration file, and each can be left out. The plan lists every one of them before anything is made.

**The usual surprises,** in the order they were met: the way out of the private network; public addresses, which are charged one by one; logs kept for ever; a standby for the database, which about doubles it; a test environment left running. `cloud/rules.md`, "Money", has the rule for each.

## When the choice is not this stack

The pack sets up nothing for it. The architect's recommendation counts that as part of the price, and never as a reason to hide the better fit. A worker follows the provider's own current instructions, the user does every step that needs an account or a card, and the same things are written down: the choice under `cloud` and `services` in the profile, a decision record, the system map.

## Supporting another cloud

A second choice for the cloud setup slot is a folder beside `cloud/`, named for the provider. The profile's `cloud.provider` says which a project uses.

1. **Run it first.** A setup is written from a real product that went live on that cloud with Zuuba managing it. Never from memory of how the provider works, and never from this pack by swapping names.
2. **Read the provider's current documentation** for every command the tools will issue, and for every claim about what bills, what cannot be changed after it is made, and what limits apply. Keep the list, with the day it was read, where a test can hold the tools to it.
3. **Say which architecture it is, in one table,** and which parts bill while idle. One architecture: the one that was run.
4. **Give it a configuration file of its own.** Every name, region, size and count is a field. No account number and no secret is one.
5. **Keep the four tools and their words:** a plan that changes nothing and is the default; changes only with a word and the account named; a check of the settings a release needs, to run before a release; teardown as a separate tool that keeps the data unless told otherwise, thing by thing; and a tool that prints what to write into the profile and the decision record.
6. **Keep the properties.** Safe to run again. Steps with a wait started first. A failed look never read as "missing". A stop that says what had been made. No secret as an argument, in a file or in what is printed.
7. **Write its rules page:** each lesson as a rule with one line of why, marked as documented or as seen in practice.
8. **Test it against a stand-in for the provider's client,** an empty account and a full one, and break each behaviour once to see its test fail.
9. **Give the other slots what they need for it:** the release commands for that cloud, and a reader for its bill in the monitoring pack.
10. **Try it on a real, empty account** in the order its own page gives, before the pack's table calls it supported.
