# Draft (architect stream): where the architect's choices are kept in the profile

Drafted 2026-11-30, in step 6 of `docs/founding.md`. Not yet confirmed by the owner. The profile format belongs to the integrator: this file proposes, it changes nothing in `profile/`.

## Decision

1. **A new optional section, `services`,** is the twelfth section of the setup interview: the domain, email out, email in, payments and the support channel. Each is left out until it is chosen.
2. **`cloud` grows from two settings to six.** Beside the provider and the region it holds what keeps the data (`database`), the cache (`cache`), how the data is backed up (`backups`) and the record of the last security review (`security_review`).
3. **One shape for every choice:** `choice`, what was chosen by its common name, and an optional `decision`, the path of the decision record that says why. The word `none` is a choice: the project decided it needs none.
4. **Two pointers join `rulebooks`:** `decisions`, the folder the project keeps its decision records in, and `system_map`, the page that says what the system is made of.
5. **Left out means not decided yet.** Setup on a running project fills in what it finds as facts, with no decision record. It never writes `none`: that is a decision, and only the user makes it.

## The settings

| Setting | Type | Meaning |
|---|---|---|
| `services.domain` | choice | The product's domain: whose account at which registrar holds it, and where its records are kept. |
| `services.email_out` | choice | What sends the product's email. |
| `services.email_in` | choice | What receives email for the product itself. `none` when it reads no email. |
| `services.payments` | choice | What takes payments. `none` when nothing is sold. |
| `services.support` | choice | How customers ask for help: the system built from the spec Zuuba ships, or another. |
| `cloud.database` | choice | What keeps the product's data: the kind of database and who runs it. `none` for a product that keeps no data of its own. |
| `cloud.cache` | choice | What keeps ready answers so the database is not asked every time. `none`, with a decision record, once the project has measured and decided against one. |
| `cloud.backups.keeps_days` | whole number, 1 or more | How many days back the data can be brought back to. |
| `cloud.backups.restore_record` | path | The document that records each restore done as a test: the date, how long it took, what was missing. |
| `cloud.security_review` | path | The document that records the last security review of the system and what it found. |
| `rulebooks.decisions` | path | The folder the project keeps its decision records in, one file each. |
| `rulebooks.system_map` | path | The page that says what the system is made of: its parts, where each runs, and what talks to what. |

Only one has an answer that suits any project: `rulebooks.decisions`, `docs/decisions`.

## Why

- **`services` as the founding document lists it.** The five things in it are bought from outside and can each be changed without moving the product. What the product runs on is `cloud`, which the format already has.
- **`database`, `cache` and `backups` under `cloud`, not under `services`.** They are where the product runs, they are usually the same provider's, and the health ladder reads them together.
- **A name and a pointer, nothing more.** The profile is what the engine and the hats read. The reasoning, the comparison and the price are in the decision record, where a person reads them. A provider's account number, plan or secret is never a setting.
- **A document, not a date, for backups and the security review.** See the health ladder's draft decision.
- **`none` as a word, not a switch.** It reads plainly in the file, it is one shape for every choice, and the format already does the same with `default` for a rulebook.
- **Pointers under `rulebooks`.** That section already holds the project's own documents that every worker is pointed at: its instructions and its feature map.

## Left to later steps

- **Where support requests are read from.** A monitoring setting, added with the hat that reads them.
- **A list of the names the product answers on** (the site, the app, the API). Kept on the system map for now. It becomes a setting when the go-live pack needs to read it.
- **More than one database or cache.** One of each is what the architect recommends and what the format holds. A project that outgrows that records the rest in its decision records until the format needs to say more.
