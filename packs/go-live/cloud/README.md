# Cloud setup: the first slot of the go-live pack

This sets up one architecture on Amazon Web Services from one configuration file. It is the architecture Zuuba has been run on. The architect's hat may recommend anything (`hats/zuuba/architect.md`); this pack sets up exactly this and nothing else.

**None of it has been run against a real account yet.** It was written from the setup of the project Zuuba was extracted from. Every command was read in the provider's documentation on 2026-11-30, and the tools are tested against a stand-in for the provider's client. "Before it is trusted" says what must be tried first, and in what order.

## What it sets up

| Part | What is made | Bills while nobody uses it |
|---|---|---|
| The private network | Inside the account's default network: private subnets with a route table of their own, a free door to file storage, and firewall groups. Only the load balancer is public. | No |
| The way out | Only if the file asks: a gateway the cloud runs, or one small machine, with one fixed public address. | Yes, by the hour |
| The database | PostgreSQL run by the provider: private, encrypted, backed up and protected from deletion from its first day. Its password is made and kept by the cloud. | Yes: by the hour, plus its disk, its backups and one stored secret |
| The operator's door | Only if the file asks: one small machine with no way in from the internet, for reaching the database by hand. | Yes, by the hour |
| The cache | Only if the file has one: a single node. | Yes, by the hour |
| File storage | One store for each name: private, encrypted, refusing unencrypted traffic. | Only by what is stored |
| Logs | A place for each service's and each function's logs, each with an end date. | Only by what is written and kept |
| Containers | An image registry, a cluster, and one service for each entry. A website is a service like any other. | Every running copy, by the second, and a public address each. The registry, by the images kept |
| The load balancer | In two zones. An encrypted door, an unencrypted door that only forwards, and one rule for each name. | Yes: by the hour, plus a public address for each zone |
| The domain | A certificate, the record that proves the domain, and a name for each service. | The zone, by the month. The certificate is free |
| Functions | Each with a role of its own, a cap on runs at once, and a schedule if it has one. | No: only when they run |
| Settings | The cloud's own settings store. The pack fills in what it knows and checks what only the user can supply. | No |
| Incoming mail | A sub-domain of its own, its records, a store and a rule that hands each message to a function. | Only by what arrives |
| Releases | A role the code host signs in to for minutes at a time, good for one repository and one branch. | No |

**Outgoing mail is not set up here.** The project this was written from sends through an outside sending service, whose domain is proved in that service's own pages. The pack keeps the sending address as a plain setting, and the service's key is a setting only the user supplies. Sending through the cloud's own mail service has not been run with Zuuba, so the pack does not offer it.

`foundation.py` and `compute.py`, read from top to bottom, are the whole of what is made. `rules.md` gives the reason behind each choice.

## The tools

| Tool | What it does | Changes anything |
|---|---|---|
| `setup_cloud.py` | Prints the plan: every thing it would make, in order, and which of them bill while idle. With its two words, makes them. | Only with `--apply` and `--account` |
| `check_settings.py` | Says which settings a release needs are missing from the store. Reads names, never a value. | Never |
| `record.py` | Prints what to write into the project's profile and the start of a decision record, and the name of every thing setup makes. | Never, and calls nothing |
| `teardown.py` | Prints what it would delete and what stays. With its words, deletes. | Only with `--apply` and `--account`; the database and each store need a word of their own |

Every tool takes `--config` with the path of the configuration file, and `--access` with the name of a sign-in the provider's client holds on this machine. Exit 0 means done, or the plan is printed. Exit 1 means it stopped on a failure and said what it had made. Exit 2 is bad usage or a bad file. Exit 3 means refused, with the reason, or, for the settings check, that something is missing.

## The order

1. **A worker writes the configuration file** from the choices the user made under the architect's hat, and commits it in the project, for example as `.zuuba/cloud.production.json`. It holds no secret and no account number.
2. **The plan, first with no access at all.** Anyone can read what would be made.

   ```
   python3 packs/go-live/cloud/setup_cloud.py --config .zuuba/cloud.production.json --offline
   ```

3. **The user does what only the user can.** Open the account. Set a warning on the bill in the provider's billing pages: the pack does not make one. Create the domain's zone and point the domain at it at the registrar. Sign the provider's client in on the machine that will run the setup ("Access").
4. **The plan again, looking at the account.** It now shows only what is missing. Bring it to the user: what will be made, what bills while idle, what cannot be undone ("What cannot be undone").
5. **On the user's word, apply.** The user gives the account's number. It is never guessed and never taken from an earlier run.

   ```
   python3 packs/go-live/cloud/setup_cloud.py --config .zuuba/cloud.production.json --apply --account <number>
   ```

   The first run ends "Not finished. Waiting on": the settings only the user can supply, the first image, and the mail service's check of the sub-domain.
6. **The user types each secret into the settings store** ("Settings and secrets"). Then:

   ```
   python3 packs/go-live/cloud/check_settings.py --config .zuuba/cloud.production.json
   ```

7. **The first image is pushed** by the release slot of this pack. Then setup again, with `--image` and that image's tag. It starts each service that does not run yet. From then on a new version is a release, never a run of setup.
8. **Write it down** ("Writing it down").
9. **A restore from a backup, done once as a test.** The health ladder asks for it (`hats/zuuba/health-ladder.md`); the pack does not do it.

Running setup again at any point is safe. It looks before it makes, it never makes a second copy, and it never deletes. When it stops, it says which step stopped, what it had made, and what may be half made.

## Who may run what

- **A plan** only looks. A worker may print one whenever it is useful.
- **Setup with `--apply` is money.** It runs only on the user's word for the plan they were shown, and the user gives the account's number. This is rule 1 of `hats/zuuba/SKILL.md`: money always needs the user.
- **Teardown with `--apply` is production data.** The words that delete the database and each store of files are copied from the user's own message, never composed.

## Access

- **What it needs.** Setup makes roles, a network and a database, so the sign-in must be allowed to create all of those: in practice an administrator of that account. A release never uses this access. It uses the narrow release role setup makes.
- **Where it is kept.** In the provider's client's own store on the machine that runs the tools, in the user's home folder. The tools hand the name given with `--access` to the client and never open those files.
- **Where it is never kept.** Not in the profile, the configuration file, the repository, the ledger or a message. Nothing the tools print holds it.
- **Short-lived.** The provider's documentation recommends a sign-in that expires and calls long-lived keys "not recommended". Use the first kind.
- **The account's number is not a secret**, in the provider's own words, and is still left out of the file: no account number is a setting in a profile (`docs/decisions/0020-services-in-the-profile.md`), and typing it is the second word that allows changes.

## The configuration file

One file for each environment. A section may be left out whole: no cache, no functions, no incoming mail. Where a section is present, a field marked "yes" must be there. A field the format does not have is an error, never ignored. `config.example.json` is a whole file for an invented project.

### At the top

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| config_version | number | yes | The version of this format. Always 1. |
| project | text | yes | The project's short name. Every name in the cloud starts with it. |
| environment | text | yes | Which copy of the system this file describes: production, test. It follows the project in every name. |
| region | text | yes | The region everything is made in. |

### settings

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| required | list | yes | Names of settings only you can supply, mostly secrets. The pack never sets them; it checks they exist. |
| write | names and values | yes | Settings the pack fills in itself, as the app's name for it and what goes in. |

### domain

Needed when there are services or incoming mail.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| zone | text | yes | The domain whose records the cloud keeps. The zone must already exist. |
| certificate_name | text | yes | The name on the certificate, for example a star and the domain. |

### network

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| public_zones | list | yes | Two zones of the region. The load balancer and the containers run in them. |
| exit | text | yes | How private parts call out: none, gateway (the cloud runs it) or instance (one small machine). |
| exit_size | text | no | The size of that machine. Needed when exit is instance. |

### network, each private subnet

At least two, in different zones, once anything is private.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| zone | text | yes | The zone of one private part of the network. |
| cidr | text | yes | Its range of addresses, free inside the account's default network. |

### database

Leave the section out for a product that keeps no data of its own.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| engine_version | text | yes | The PostgreSQL version. |
| size | text | yes | The size of the database's machine. |
| storage_gb | number | yes | Disk for the database, in gigabytes. |
| name | text | yes | The name of the first database inside it. |
| user | text | yes | The name of its owner account. The password is made and kept by the cloud. |
| keeps_days | number | yes | How many days back the data can be brought back to. |
| standby | true or false | yes | Whether a second copy stands by in another zone. It about doubles the price. |
| deletion_protection | true or false | yes | Whether one command can delete it. Leave true outside a scratch environment. |
| max_connections | number | yes | How many connections this size of database takes. |
| reserved_connections | number | yes | How many of those the database keeps for itself and for you. |
| operator_door | true or false | yes | Whether a small machine with no way in from the internet is kept for reaching the database by hand. |
| door_size | text | no | The size of that machine. Needed with operator_door. |

### cache

Leave the section out to have no cache.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| size | text | yes | The size of the cache. Leave the whole section out to have no cache. |
| engine_version | text | yes | The cache's version. |

### storage, each store

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| name | text | yes | A short name for one store of files. |
| expire_days | number | no | Delete files older than this. Left out, files are kept. |
| browser_uploads_from | list | no | The web addresses a browser may upload from, straight to the store. |

### logs

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| keep_days | number | yes | How long logs are kept. |

### load_balancer

Needed when there are services.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| idle_seconds | number | yes | How long an idle connection is held. |

### containers

Needed when there are services.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| architecture | text | yes | The kind of processor the containers are built for: ARM64 or X86_64. |
| spare_capacity | true or false | yes | Whether copies beyond the first run on capacity the cloud may take back. |

### services, each service

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| name | text | yes | A short name for one container service: api, web. |
| host | text | yes | The name it answers on. A website is a service like any other. |
| port | number | yes | The port its container listens on. |
| health_path | text | yes | The path that answers when the service is well, without asking the database. |
| cpu | number | yes | Processor for one copy, in the cloud's units. |
| memory | number | yes | Memory for one copy, in megabytes. |
| copies | number | yes | How many copies run. |
| max_percent_during_release | number | yes | How many copies may run during a release, as a share of copies. |
| database_pool | number | no | The most database connections one copy holds. Left out, it holds none. |
| sticky | true or false | no | Whether a visitor keeps reaching the same copy. |
| settings | list | no | Settings handed to the container as it starts. A copy cannot start while one is missing. |
| storage | list | no | The stores of files it may read and write. |
| environment | names and values | no | Plain values for the container. Never a secret. |
| keep_images | number | yes | How many built images are kept. |

### functions, each function

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| name | text | yes | A short name for one function. |
| runtime | text | yes | The language runtime it runs on. |
| handler | text | yes | Where in its code it starts. |
| timeout_seconds | number | yes | The longest one run may take. |
| memory_mb | number | yes | Memory for one run. |
| reaches_database | true or false | yes | Whether it opens a database connection. If so it runs inside the private network. |
| at_once | number | no | The most runs at the same moment. Needed for one that reaches the database. |
| schedule | text | no | When it runs by itself, as a rate or a cron expression. |
| storage | list | no | The stores of files it may read and write. |

### email_out

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| from | text | no | The address the product's own mail comes from. |

### email_in

Leave the section out when the product reads no mail.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| domain | text | yes | A sub-domain of its own that receives mail for the product. |
| function | text | yes | The function handed each message. |
| keep_days | number | yes | How long received mail is kept. |

### deploy

Leave the section out and no release role is made.

| Field | Holds | Needed | Meaning |
|---|---|---|---|
| repository | text | yes | The repository releases start from, as owner and name. |
| branch | text | yes | The only branch that may release. |
| subject | text | no | Only for a repository the code host names with numbers: the whole name it signs in under. |

**What the pack can fill in** (the right-hand side of each entry under write): the database's host, port, name, user and where its password is kept; the cache's host and port; a store of files, by its short name; the address outgoing mail comes from; the sub-domain incoming mail arrives on. Each is written as in the example file: the section, a dot, and the fact.

**Sizes and limits are yours to choose and to look up.** The pack holds no size and no price. How many connections a size of database takes is in the provider's documentation, as a sum over the machine's memory.

## Settings and secrets

- **Every setting lives in the cloud's own settings store**, under the project's short name and the environment's name. A service reads its settings as it starts; so can a function.
- **The pack never holds a secret.** It never reads one, never takes one as an argument, never prints one and never writes one to a file. The user types each one straight into the store: in the provider's console, as an encrypted parameter, under the path the settings check prints as `store`.
- **The database's password is the cloud's.** The cloud makes it, keeps it in its secret store and, by default, changes it every seven days. The pack writes down where it is kept, as a plain setting, and lets what connects to the database read it. **The app must fetch the password when it connects, not once when it starts,** or it stops connecting after a change.
- **Check before a release, not after.** A copy of a service is refused its start while a setting it is handed is missing. The settings check exits 3 and lists them, so a release can stop before it begins.

## What cannot be undone

- **The database's encryption.** It is on from the first day because it cannot be switched on afterwards without rebuilding the database.
- **The region the data sits in.**
- **The names of the file stores.** They are shared with every customer of the cloud.
- **A deleted database.** Teardown takes one last backup first; nothing else comes back.

## Writing it down

`record.py` prints three things for a worker to put into the project as one change of size `small`, the way the architect's hat says a choice is written down:

- **For the profile:** `cloud.provider`, `cloud.region`, `cloud.database`, `cloud.cache` and how far back backups reach (`cloud.backups`), and `services.email_in`. Each choice points at the decision record.
- **The start of a decision record,** for the folder `rulebooks.decisions`: what was set up, what bills while nobody uses it, what cannot be undone. The why, the comparison and the price come from the report the user chose from. The tool marks where they go.
- **The names of everything setup makes.** The system map (`rulebooks.system_map`) is written from these, and the release commands need them.

Left to the user and to later work, and said in the tool's answer: the record of a restore done as a test (`cloud.backups`), the security review (`cloud.security_review`), whose account holds the domain (`services.domain`), and what sends mail (`services.email_out`).

## Separate environments

One file each. The environment's name is in the name of everything made, so two environments never share a database, a store, a role or a setting. They do share what belongs to the account or the domain: the zone, a certificate of the same name, the trust in the code host, and the account's one active set of rules for incoming mail. Teardown leaves all of those alone.

A test environment is made cheap by its file: smaller sizes, one copy, no standby, no way out, no cache. Never by leaving out encryption or backups. The pack stops nothing overnight; a database that is stopped by hand is started again by the cloud after seven days.

## Before it is trusted

On a real, empty account, in this order. Each step is a plan first, then an apply.

1. **A plan against the empty account.** It only reads. It shows whether each "does not exist" answer is read as missing and not as a failure.
2. **Network, storage, logs and roles only** (a file with no database, no services, no way out). Then again: the second run must make and change nothing.
3. **The database.** Whether the provider takes these options together, how long the wait is, and whether where the password is kept comes back.
4. **A store of files in the provider's oldest region**, where the tool has to try a second way.
5. **The certificate and its record** in a real zone, and the wait for it.
6. **The load balancer, its doors, rules and names.**
7. **A first image and the services.** Whether a copy starts with a public address, and what the provider says when a setting is missing.
8. **Functions**, with a brand-new role and with a cap on runs at once in a new account.
9. **The way out as a machine,** then as a gateway: the first-start script on today's machine image, and the check that it forwards.
10. **The operator's door,** and a session through it to the database.
11. **Incoming mail** on a real sub-domain, in an account with no active set of rules and in one with a set.
12. **The release role,** by starting one release from the code host.
13. **Teardown,** without its words and then with them, and what the provider refuses to delete while something still leans on it.
14. **The bill after a week,** against the list of what bills while idle.

## What it does not do

- A warning on the bill. Reading the bill is the cost controller's hat.
- Alarms and dashboards. Production errors are read on a schedule, under the on-call hat.
- Outgoing mail, payments, the support channel.
- Queues, a public store of files, the load balancer's own request log, a network of the project's own in place of the account's default one.
- Changing a database that exists. Where it differs from the file, the plan says so and changes nothing.
- A release. That is the pack's second slot.
