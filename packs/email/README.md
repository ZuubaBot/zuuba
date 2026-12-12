# Email pack

**The slot:** how an announcement the user approved reaches the product's customers. The announcement playbooks (`playbooks/announcement-draft/`, `playbooks/announcement-send/`) say what to write, who approves and when it may go. They name no email service. A **sender** is the playbook that knows how to do those steps in one service, as a reader knows how to read one tool.

**The supported choice:** Resend, through its broadcasts: `send-resend/`.

| File | What it is |
|---|---|
| `send-resend/SKILL.md` | The sender, in the open skill format: what it keeps, its commands, every refusal, its access, what the service's documentation confirmed. |
| `send-resend/resend.py` | The tool. Python, standard library only, for Python 3.9 and later. |
| `email.example.json` | The project's configuration, `.zuuba/email.json`, as an example. |
| `test_resend.py` | The tests, against a stand-in for the service. |

**None of this has been run against a real Resend account.** "Before the first real send" on the sender's page is the order to try it in.

## Why broadcasts

A broadcast is one message to a list the service already holds. The service keeps who agreed to hear from the product, shows each reader an opt-out link, and never sends to someone who opted out. So:

- **No customer's address is on the machine longer than it takes to count them,** and none is ever in a draft, a message or the ledger.
- **Opting out works without any code in the product.** Zuuba never writes product code; an opt-out page of the product's own would be product code.
- **One send is one request,** and a broadcast that has left the draft state cannot be sent again. Sending one by one would need a record of who was reached, kept across machines and crashes, so that a re-run never mails anyone twice.

## Turning it on

1. **The domain.** The sending domain is a sub-domain kept for announcements, verified in Resend. Setting up a domain's records is not this pack's.
2. **The list.** In Resend's console, a list (Resend calls it a segment) of the people who agreed to hear from the product. How people get onto it, and that they agreed, is the product's own: a box at sign-up, an import of people who said yes. Never an import of every customer.
3. **The key.** The user makes one in Resend for this pack and puts it in the access file on each machine that may send (the sender's page, "Access").
4. **The configuration.** `.zuuba/email.json` in the project, from `email.example.json`, landed like any other change.
5. **The profile.** Two settings, through a change of its own: the announcement routes in `routing.procedures` name the two announcement playbooks, and the sender is named (proposed as `marketing.sender`) as `send-resend`, with the playbook's folder where the project's sessions can read it.
6. **Try it** in the order the sender's page gives.

## What differs from what was run

The first project announced its features through Resend for months, but not this way. Each difference below is something a real run has not yet confirmed.

| Here | On the first project | Why |
|---|---|---|
| A broadcast to a list the service holds. | The product's own server sent one email per person through Resend, from a list it built from its own data, and kept a record of each delivery. | Zuuba never writes product code and never holds the list. The guarantees the server's record gave (no one mailed twice, a re-run safe) come here from the broadcast's own state. |
| Resend's own opt-out link and opt-out list. | The product's own opt-out page, an opt-out list in its own data, and the headers mail apps use for a one-click unsubscribe. | The same reason. Whether Resend adds those headers to a broadcast is not in its documentation. |
| An approval is of one fingerprint: the words, the sender, the reply address and the list, as the service holds them. | The person sending confirmed the list, saw a test copy, then approved the send in the same session. | The approver is often on a phone, and the send may run hours later on another machine. A fingerprint lets the tool check that what goes is what was approved. |
| The test copy is sent before the approval, by `draft`. | The test copy was sent after the list was confirmed, before the last approval. | So the approver has seen the real email when they say yes, and a fingerprint cannot exist without one. |
| The postal address is in every announcement. | Product updates carried none; the standalone version carried one. | The United States' rules for commercial email ask for one, and say that a message is not exempt only because it goes to existing customers (Federal Trade Commission, "CAN-SPAM Act: A Compliance Guide for Business", read 2026-12-02). Whether an announcement is commercial is a legal question; carrying the address is the safe side of it. |
| Segments by what each reader may open are the user's lists in Resend, one list per announcement. | The server worked out, per person, which announced features their plan granted, and grouped them. | Which plan someone is on is the product's data. A project that needs this makes a list per group in Resend, and the draft names the narrower list. |

## Adding another email service

A second choice is a folder beside `send-resend/`, named `send-` and the service.

1. **Run it first,** on a real product, the way "Before the first real send" does for this one.
2. **Read the service's current documentation** for every call it makes, and write the day it was read on its page.
3. **Keep the same commands and words:** `check`, `draft`, `send`, `status`, `cancel`; the same exits; the same refusals where they apply.
4. **Keep the guards in the tool, not only on the page:** a fingerprint only after a test copy; a send only of the fingerprint approved and to no more people than approved; never twice; an unknown outcome is treated as sent; the opt-out link, the postal address and a reply address a person reads in every announcement; people counted, never printed.
5. **Read the same package** (`playbooks/announcement-draft/package.md`) and turn its markers into the service's own words.
6. **Test it against a stand-in** for the service, and break each guard once to see its test fail.

## Tests

```
python3 -m unittest discover -s packs/email -p 'test_*.py'
```

They reach no real service: the service is a stand-in on this machine's loopback address, and the tool refuses any other stand-in address.
