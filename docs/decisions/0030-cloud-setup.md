# 0030: The go-live pack's cloud setup

Drafted 2026-11-30 by the stream that wrote `packs/go-live/cloud/`. Not yet confirmed by the owner. The integrator numbers it.

**Nothing in it has been run against a real account.** It is written from the setup of the first project, read against the provider's documentation, and tested against a stand-in for the provider's client.

## Decision

1. **The cloud setup slot has one supported choice: one architecture on Amazon Web Services.** It is the first project's: the account's default network with private subnets added, a managed PostgreSQL database, an optional single-node cache, container services behind one load balancer, functions, file storage, the provider's settings store, incoming mail, the domain's records and certificate, and a role for releases. `packs/go-live/cloud/README.md` has the table.
2. **Everything true of one project is in a configuration file of the pack's own,** one for each environment, committed in the project. It holds no account number and no secret. The pack's code holds no region, size, name or price, and a test refuses one.
3. **It is Python, standard library only, calling the provider's command-line client.** The source was shell. One part stays shell: the script a new exit machine runs on its first start, because that is what a machine runs before anything is installed on it.
4. **Four tools.** Setup, a check of the settings a release needs, teardown, and a tool that prints what to write down. Every call to the provider goes through one module, which tells a read from a change.
5. **The plan is the default and changes nothing.** Changes take two words: `--apply`, and the account's number, which must be the account the sign-in belongs to. A plan can also be printed with no access at all.
6. **Setup looks before it makes, never makes a second copy, never deletes and never re-points.** Where what exists differs from the file, it says so. A failed look stops the run; only the one error that means "it does not exist" is read as missing.
7. **Steps with a wait are started first and waited for last:** the certificate and the mail sub-domain at the very start; the database and the cache as soon as the network exists, and waited for after everything that does not need them.
8. **The database's password is made and kept by the provider's secret store.** No tool ever holds it. A password a setup script makes has to be kept somewhere, and every copy is one more place it can leak.
9. **The database sits in the private subnets.** A database in the default subnets with its public address switched off is private too; this one is the plainer to explain.
10. **Connections are counted in the configuration file's own check.** The copies of each service at the height of a release, times its pool, plus each function's cap, against what the database takes. A file whose sum is too high is refused before anything is made.
11. **The way out of the private network is a choice of three: none, a gateway the provider runs, or one small machine.** None is right unless a private function must call out.
12. **Setup starts a service once and then leaves it alone.** A new version is the release slot's. Setup never registers a new version of a running service.
13. **Teardown is a separate tool.** It keeps the database, and each store of files, unless given a word that names that very thing; it takes one last backup before deleting a database; and it never deletes what other environments may share (the certificate, the zone, the mail records, the account's trust in the code host) or the settings store.
14. **Outgoing mail is not set up.** The first project sends through an outside service. Sending through the provider's own mail service has not been run, so the pack does not offer it.
15. **No warning on the bill, no alarms and no dashboards are made.** Alarms and dashboards that nobody reads cost money and catch nothing; production errors are read on a schedule instead. The plan reminds the user to set a warning by hand.
16. **A list of every command the tools issue is kept with the day it was read in the documentation,** and what about each is not documented. A test keeps the list equal to what the tools issue.

## Why

- **A file of its own, not the profile.** The profile holds a choice and a pointer (`0020-services-in-the-profile.md`). Sizes, ranges of addresses and counts are forty settings no hat reads. The file sits beside the profile and is reviewed the same way.
- **The account's number as the second word.** The first project's setup asked "proceed as this account?" at a prompt. A worker has no prompt, and a stale sign-in to another account is the cheapest way to build in the wrong place. Naming the account is a word a person has to mean.
- **One door for every call.** "A plan calls nothing that changes anything" is then one rule in one place, and so is "no call that would print a secret".
- **Filtering in the tool's own code.** A check for a database open to the internet that asks the provider's client to filter can get an empty answer on a rule that is there, and report "closed" while it is open.
- **The provider keeps the password.** The rule for this pack is that no secret is an argument, printed, logged or written to a file. A password the tool generates has to pass through one of those. The price is that the provider changes the password every seven days by default, so the app must fetch it when it connects.
- **Start once, then leave alone.** The release playbook's base is what production runs (`0011-release-seam.md`). A setup that could change that would be a second way to release.
- **Keeping what is shared.** Two environments in one account share a certificate, a zone and the account's one active set of mail rules. Tearing down a test environment must not take production's with it.

## Verified before designing

Read on 2026-11-30 in the provider's command reference (AWS CLI 2.43.0), user guides and pricing pages, by four documentation readers, each given the exact commands and options: every command in `packs/go-live/cloud/verified.json`, with its options, the fields of its answer and the error that means "does not exist".

Corrected by that reading, against what the first project's scripts did or what was first written:

- The client's error line has a new default form. The tools ask for the old one and read either.
- Two options take their value only as JSON in the reference: a machine's disk, and a service's release settings.
- The options that start a listing of records at a name are not on the reference page. The documented query is used.
- The client's own waits give up after five minutes (a certificate) to thirty (a database). The tools ask again.
- Where a mail sub-domain's signing keys are published differs from region to region. The tools ask.
- The newer cache engine cannot be made by the single-node call the first project used.
- The code host signs newer repositories in under a different name. The file can give it whole.
- The provider says an account's number is "not considered secret, sensitive, or confidential".

Billing facts confirmed on the pricing pages: the gateway by the hour and by the gigabyte; every public address by the hour, in use or not, including a load balancer's and a container's; the door to file storage without charge; the load balancer by the hour; a stored secret by the month; the settings store's standard settings without charge; the zone by the month; a certificate used with a load balancer without charge.

## Not verified

- **Nothing has been run.** `packs/go-live/cloud/README.md`, "Before it is trusted", is the order to try it in.
- The error a brand-new role or machine identity gives. The tools try again on the errors the first project saw.
- The error the provider's oldest region gives when it is named as a store's location. The tools try without it on one error code, which is documented only in general.
- What the mail service answers when the account has no active set of rules.
- Whether a container may have a public address under the ordinary kind of release: one reference page says no and its own example says yes. The pack follows the example.
- That one copy stays on ordinary capacity when its weight is zero: shown in the provider's blog and seen on the first project, not spelt out in the reference.
- That a copy is refused its start while a setting is missing: seen on the first project; the documentation says it only of the secret store.
- Whether the reference's note that the default disk type needs a speed to be given applies at this size. The tools leave the disk type out and take the default.

## Left to later steps

- **Trying it** on a real, empty account, and correcting it.
- **A warning on the bill,** made by the pack before anything that bills.
- **Outgoing mail on the provider's own service,** once a project has run on it.
- **Extras some projects add:** queues, a store of files for images in mail, the load balancer's request log, alarms, a nightly stop for a test database.
- **A network of the project's own** in place of the account's default one.
- **How the manager learns what the pack sets up,** so the architect's recommendation can say "set up by the pack" or "by hand".
- **Where the configuration file lives,** and whether setup at interview time writes its first draft.
