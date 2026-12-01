# The rules behind the cloud setup

Each rule here was paid for on a live product, or read in the provider's documentation, or both. Each has one line of why. The tools follow them; this page is where a person reads them.

Every rule says where it comes from:

- **(documented)** read in Amazon Web Services' own documentation on 2026-11-30.
- **(seen in practice)** learned on the project this pack was written from, and not found in the documentation.

## Money

- **Everything that bills while idle is named before it is made.** The plan marks each one and lists them again at the end. A first bill is where a small project gets hurt without warning.
- **The way out of the private network is never made unless the file asks for it.** A gateway is charged for every hour it exists and again for each gigabyte, whatever passes through it. It is the usual surprise on a first bill. (documented)

| The way out | Fits when | What it costs |
|---|---|---|
| none | Nothing private has to call out to the internet | Nothing |
| gateway | A private function must call out, and nobody on the project will look after a machine | The most: by the hour and by the gigabyte |
| instance | The same, and the cost matters more than an hour of that function being cut off | Far less than the gateway: one very small machine. But it is one machine, in one zone, that the project owns and must replace when it fails. The provider recommends the gateway over this. (documented) |

- **File traffic never goes through the paid way out.** The private subnets get a door of their own to file storage, which has no charge. (documented)
- **Every public address is charged by the hour, in use or not.** So the load balancer sits in exactly two zones, the fewest it takes, and the fixed outgoing address exists only with a way out. (documented)
- **Logs have an end date before anything writes to them.** A log group the cloud makes by itself for a function keeps everything for ever. (documented)
- **Built images are kept by count,** the newest few. A registry that keeps every image grows with every release.
- **With spare capacity, one copy always runs on ordinary capacity.** The cloud takes spare capacity back at two minutes' notice (documented). With equal weights every copy ran on ordinary capacity for months: the saving was configured and never happened (seen in practice).
- **A warning on the bill comes before the first thing that bills.** The pack does not make one. The plan says so every time.
- **No alarms and no dashboards are made.** On the project this was learned on they were deleted to cut cost, because nobody read them. Production errors are read on a schedule instead. (seen in practice)

## Data

- **The database is encrypted when it is made.** It cannot be switched on later: the only ways are a copy into a new, encrypted database and a swap, with the product stopped while it happens. (documented)
- **The database is private from its first day.** It has no public address, it sits in the private subnets, and it is reached only by naming the group that may reach it, never an address range.
- **A database open to the internet stops the run.** The check reads every shape such a rule takes: the exact port, a range that holds it, all traffic (a rule that carries no ports at all), old-style addresses and new. It is done in the tool's own code. A check that asked the cloud to do the filtering read as "closed" for months while the database was open. (seen in practice)
- **Backups are never set to zero,** which switches them off (documented). The file says how many days back they reach.
- **It is protected from deletion,** and teardown takes one last backup before it deletes. The option that skips that backup is never passed.
- **The database's password never passes through a tool, a command line or a file.** The cloud makes it and keeps it in its secret store. By default the cloud changes it every seven days, so the app must fetch it when it connects. A database set up this way cannot have a read-only copy added. (documented)
- **Connections are counted before anything is made.** Every copy of the app holds its whole pool, old and new copies run side by side during a release, and each run of a function holds one more. A small database takes few: the limit is a sum over its memory (documented). A release at twice the copies used up every connection and failed the app's own start (seen in practice). The file is refused when its sum is over the limit.
- **A function that reaches the database has a cap on runs at once.** Without one, a burst of runs takes every connection. If the cap cannot be set, the run stops: that failure is never swallowed. The provider refuses a cap that leaves its account with too little uncapped room, which a new account can hit (documented).
- **Nothing is kept only in the cache.** It is reached only from the app's group and has no password of its own (seen in practice), and everything in it can be rebuilt.
- **A store's settings are put again on every run.** A store that was made, and whose settings then failed, said "already exists" on every later run and stayed wrong. (seen in practice)
- **The calls that set a store's rules replace the whole set.** What the tool puts is everything the store will have. (documented)
- **A store's name is shared with every customer of the cloud,** so the account's number is part of it. (documented)
- **Mail from strangers is kept apart and not for long.** Only the mail service may write to that store, only from this account, only under one prefix, and everything in it has an end date.

## Network

- **The private route table is made before the private subnets.** A new subnet would otherwise sit, for a moment, on the main table, whose way out is the open internet.
- **Containers run in the public subnets with a public address each, behind a firewall that lets in only the load balancer.** A container must reach the internet to fetch its image (documented), and this way it needs no paid way out. The price is one public address for each copy.
- **A function that reaches the database runs inside the private network,** and from there it has no internet at all without a way out. (documented)
- **The operator's door has no key and no way in.** It is one small machine reached only through the cloud's own session service, which needs no open port (documented). It has to call that service itself, so it needs a way out.
- **The exit machine forwards for the private subnets and for nothing else,** and the check that would stop it forwarding traffic not its own is switched off (documented).
- **The exit machine gets the route only once it says it forwards.** It is asked directly. The signal that a machine's first start has finished is not trusted: on the smallest size it never arrived, while the machine was in fact ready. (seen in practice)
- **One token for every attempt to start a machine.** A start that succeeded behind a failed answer is then not repeated. (documented)
- **An idle connection is closed after minutes, not an hour.** Phones on mobile networks lose a quiet connection without being told, and a long hold left the app sending into nothing. The app's own keep-alive must be longer than the load balancer's. (seen in practice)
- **A name the load balancer does not know gets a plain not-found.** Nothing is served by default.

## Settings a release needs

- **They are checked before a release, never found out from a failed start.** A copy is refused its start while a setting it is handed is missing. (seen in practice; the documentation says it only of the secret store)
- **The pack never writes a made-up value.** An app that loads every setting takes a placeholder for a real one, and then fails later and further from the cause. Missing stays missing. (seen in practice)
- **A setting the app shows to customers is written last.** The address for incoming mail is written only when mail can really arrive. (seen in practice)
- **A function exists before a release updates it.** A release changes a function's code and cannot make the function. Setup runs first in every environment. (seen in practice)

## Running it again

- **Look, then make.** Everything is found again by its name.
- **A look that fails stops the run.** Only the one error that means "it does not exist" is read as missing. A failure read as "missing" is how a second machine was nearly started. (seen in practice)
- **A role's rights are compared on every run,** not only when it is made. Rights written once froze at an old list, and what was added later silently did not work. (seen in practice)
- **A schedule is put on every run.** "It exists, skip" left a changed schedule unchanged in every environment that already had one. (seen in practice)
- **A rate of one takes the unit without an s.** The provider refuses the other spelling (documented). The file is refused before anything is made.
- **A service that runs is left alone.** A new version is a release.
- **Setup deletes nothing and re-points nothing.** Where what exists differs from the file, the plan says so.
- **A wait that runs out is not a fault.** The provider's own waits give up after minutes: five for a certificate, thirty for a database (documented). The tool asks again, and if it still runs out it says so in those words.

## Mail and the domain

- **Incoming mail lives on a sub-domain of its own.** The main domain's mail records are what people's own mailboxes hang on, and they are never read for change or written.
- **A sub-domain that already receives mail somewhere else is never taken over.** The run stops.
- **The account has one active set of rules for all incoming mail.** The pack adds its rule to that set. It never switches to another set, which would silently turn every other rule off. Only where no set is active does it make one. (documented)
- **The mail service is allowed to call the function before the rule is made.** The service checks when the rule is made. (documented)
- **Where the signing keys are published is asked, never assumed.** It differs from region to region. (documented)
- **Records go in the public zone.** A private zone of the same name answers nothing on the internet.
- **A name that points somewhere else is shown as a change.** It moves real traffic, and the plan must not hide it among things made new.
- **The certificate renews by itself while the record that proves the domain stays** (documented). Teardown leaves both.
- **The zone is the user's.** Creating it and pointing the domain at it are done by the person who owns the domain.

## Access

- **A release never uses setup's access.** It signs in from the code host for minutes at a time, as a role good for one repository and one branch. No stored key exists to leak. (documented)
- **The code host names newer repositories differently when it signs in.** The file can give that name whole. (documented by the code host)
- **Changes take the account's number, typed.** A stale sign-in to another account is the cheapest way to build in the wrong place.
- **One role for each service and each function,** with only what it calls.

## Traps in the provider's client

| The trap | What the tools do |
|---|---|
| Its error line changed form, and the old form is now something to ask for. (documented) | They ask for the old form and read the code from either. |
| A wait that ran out and a plain failure end with the same number. (documented) | They tell them apart by the message. |
| One listing takes `--filter` where every other takes `--filters`. (documented) | The spelling is in one place. |
| A listing that "starts at" a name hands back the next record when that name is not there. (documented) | They list, then pick out the record by name and type themselves. |
| A cluster or service that was deleted is still listed, as inactive. (documented) | They ask whether it is active, never whether it is listed. |
| A call that sets a schedule's target can fail in part and still report success. (documented) | They read the count of failures in its answer. |
| The key that names who may call a function is written in two cases across the provider's own pages. (documented) | They compare it without regard to case. |
| A role or a machine's identity made a moment ago is not usable at once. (documented; the error it gives is not) | They try again a few times on the error that was seen in practice. |
| The listing of certificates leaves out every kind of key but the default one. (documented) | They ask for the default kind, so what they made is what they find again. |
| The single-node call cannot make the provider's newer cache engine. (documented) | The cache is made with the engine that call takes. |
| The provider's oldest region refuses to be named as a store's location; every other must be. (documented; the error it gives is not) | They name it, and on that one refusal try without. |
| A nested filter in the client's own query language read empty on a rule that was there. (seen in practice) | They take the whole answer and filter it in their own code. |

`verified.json` lists every command the tools issue, and what about each is not in the documentation. A test keeps that list equal to what the tools really issue.
