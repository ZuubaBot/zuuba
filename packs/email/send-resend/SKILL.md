---
name: send-resend
description: Sends a product's announcements to its customers through Resend's broadcasts, for the announcement playbooks. Puts a finished draft into Resend as a broadcast that is not sent, mails a test copy to the project's own reply mailbox, counts who would receive it without naming anyone, and sends it only when the draft and the list are exactly what was approved. Never sends the same broadcast twice. Use when the announcement playbooks hand a draft to the sender and the project's outgoing email is Resend.
---

# Sending announcements with Resend

You are the part of the announcement playbooks that knows one email service. They say what to write, who approves and when to send; you know how to do each of those in Resend. **You never decide to send.** You send only what the announcement send playbook hands you, with the approval it carries.

Everything is done by the script `resend.py` beside this page. **Never call the service by hand,** never send from its console on a worker's own judgement, and never write a request of your own. The script is where the guards are.

## What it keeps

1. **Nothing reaches a customer except through `send`,** and `send` goes ahead only when the broadcast the service holds has the fingerprint that was approved, and the list holds no more people than the approval said.
2. **A fingerprint exists only after a test copy went out.** `draft` prints one only once a test copy of that exact broadcast has been mailed to the reply mailbox. Nothing can be approved that nobody was able to look at in a real inbox. `status` never prints one.
3. **A broadcast is sent once.** `send` refuses anything the service no longer holds as a draft. A draft that went out is never copied into a new one to "try again": a new broadcast mails everyone again.
4. **An outcome it could not learn is said as `may-have-gone`,** and is treated as sent. It is never retried.
5. **Every draft carries the way out:** the service's own opt-out link, the sender's postal address, and a reply address on a mailbox a person reads. A draft without them is refused before the service is asked anything.
6. **The people are counted, never named.** The list is read on this machine to count who would receive it and who has opted out. No address is printed, written to a file or put in a message. The service, which already holds the list, is the only place it lives.
7. **A draft holds no customer's address.** One that holds an email address other than the sender's or the reply address is refused.
8. **The key is this pack's own,** kept on the machine (Access, below). It is never an argument, never written and never printed.

## What you are given

- **The configuration:** the project's `.zuuba/email.json`. It is committed in the project and holds no secret. `email.example.json` in this pack shows it.

  | Setting | What it is |
  |---|---|
  | project | The project's short name, as in the profile. It says where the machine keeps the key. |
  | service | The word resend. |
  | from | Who the announcement is from: a name and an address on the sending domain. The domain must be verified in Resend. Keep announcements on a sub-domain of their own, apart from the product's own mail (the architect's hat, "Email, out and in"). |
  | reply_to | A mailbox on another domain that a person reads. Replies are how many people ask to stop, and the test copy goes there. |
  | list | The id, in Resend, of the list of people who agreed to hear from the product (Resend calls a list a segment). |
  | postal_address | The sender's postal address, for the foot of every announcement. |
  | test_to | Optional. More of the team's own addresses for the test copy. Never a customer's. |

- **A draft package,** a folder in the form the announcement draft playbook's `package.md` gives: announcement.json, email.html, and email.txt if there is one. A package may name a narrower list of its own (`list` in announcement.json).

## The commands

```
python3 resend.py check  --config <file> [--list <id>]
python3 resend.py draft  --config <file> --package <folder> [--broadcast <id>]
python3 resend.py send   --config <file> --broadcast <id> --fingerprint <f> --people <n> [--at <when>]
python3 resend.py status --config <file> --broadcast <id>
python3 resend.py cancel --config <file> --broadcast <id>
```

| Command | What it does |
|---|---|
| **check** | Reads only. The sending domain is verified; the reply address is one a person reads; the list exists; how many on it would receive an announcement and how many have opted out. |
| **draft** | Everything `check` does, then puts the package in as a broadcast that is not sent (or changes an existing one that is still a draft, with `--broadcast`), reads it back, mails a test copy to the reply mailbox and anyone in test_to, and prints the broadcast's id, its fingerprint and the count. Run it again after every edit: each version gets its own test copy and its own fingerprint. |
| **send** | Reads the broadcast back. It must still be a draft, have the fingerprint given and go to no more people than `--people`. Then it sends it, or schedules it for `--at` (a moment written the standard way, with its zone), and reads back what the service now holds. |
| **status** | What the service holds now: draft, scheduled, queued, sent or canceled. |
| **cancel** | Only on the user's word. A scheduled broadcast goes back to being a draft and nothing is sent. A queued one stops for the people not yet reached; what went cannot be recalled. |

The markers in a package become the service's own words: the first name becomes Resend's contact field with the package's fallback word, the opt-out link becomes Resend's unsubscribe link, and the postal address is written in from the configuration. In the test copy the first name is the fallback word and the opt-out link is a reply to the reply mailbox, because a test copy is not sent to anyone on the list.

**Exit 0** means it was done. **Exit 3** means it refused, and nothing was changed. **Exit 1** means it failed, or the outcome is not known. **Exit 2** means it was asked wrongly. Every answer is one JSON document; a refusal carries `fault`, `error` and `fix`.

## When it says no

| `fault` | What it means | What to do |
|---|---|---|
| `bad-config` | The configuration is missing a setting or has one this pack does not know. | Mend the file through a change of its own. |
| `bad-arguments` | The command was given wrongly. | Read this page again. |
| `bad-address` | A stand-in for the service was named that is not on this machine. | Only tests name one. |
| `no-access` | No key on this machine, or an access file others can read. | The user puts the key in place, at the machine. Never ask for it in a message. |
| `refused` | The service turned the key or the request away. | Say what it said. If it is the key's right, the user decides whether to give the key more. Never borrow another key. |
| `not-found` | The list or the broadcast does not exist. | Check the id. |
| `unreachable` | The service could not be reached. | Nothing was sent to anyone. Try later. |
| `service-error` | The service answered with a fault of its own. | Try later; say it if it stays. |
| `not-allowed-here` | The script was about to make a call it does not list. | A fault in the script. Stop. |
| `domain` | The sending domain is not verified, or not in the service. | The domain's records must be put right first; that is setting up the domain, not this pack. |
| `reply-to` | Replies would go nowhere a person reads. | Change reply_to. |
| `empty-list` | Nobody on the list would receive it. | Say so. Nothing is sent to nobody. |
| `too-many` | The list could not be counted to its end. | Stop; say so. |
| `bad-package` | The draft lacks the opt-out link or the postal address, shows a web address as text, links to something that is not a public secure address, holds a stranger's email address, or has a marker this pack does not know. | Back to the draft playbook. Nothing was asked of the service. |
| `not-a-draft` | The broadcast has already left the draft state. | It is never sent again. Report what `status` says. |
| `test-failed` | The service refused the test copy. No fingerprint was given. | Mend what it said and run `draft` again. |
| `test-unknown` | The test copy may or may not have gone. No fingerprint was given. | Look in the reply mailbox, then run `draft` again. |
| `not-what-was-approved` | The broadcast changed after it was approved. | Nothing was sent. It goes back to the approver with a new test copy. |
| `more-people` | More people are on the list than were approved. | Nothing was sent. The approver is asked again, with the new number. |
| `may-have-gone` | The send was asked for and the answer was lost. | **Treat it as sent.** Read `status` later. Never send it again and never make a new draft of it. |
| `cannot-cancel` | Only a scheduled or queued broadcast can be stopped. | Say what it is now. |
| `tool-broke` | A fault in the script itself. | Treat any send as may-have-gone. |

## Access

The script reads its key from ZUUBA_RESEND_KEY: in the environment, or else in the access file email.env in Zuuba's folder for the project on this machine (`.zuuba/<project>/` in the user's home folder), one line, readable by its owner only. A file others can read is refused.

The key is made by the user in Resend's console, for this pack alone. Resend offers two kinds: one that can only send emails, and one with full access. Try the sending-only kind first; if Resend refuses it for broadcasts, the full kind is needed, and the user is told plainly that such a key could also change the list and the domains, which this script never does.

## The calls it makes

Every call goes through one place in the script, which refuses any call not on this list. A test holds it to the list.

| Call | Why |
|---|---|
| List the domains | Is the sending domain verified? |
| Read a list (a segment) | Does it exist, and what is it called? |
| List the contacts of a list | To count who would receive it and who opted out. |
| Make a broadcast, with send off; change one that is a draft | The draft. |
| Read a broadcast | Its state and its words, for the fingerprint. |
| Send or schedule a broadcast | The send, once approved. |
| Cancel a broadcast | On the user's word. |
| Send one email | The test copy, with a key that makes a repeat of the same test within a day a no-op. |

## Before the first real send

On a real account, in this order, each only after the one before gave the expected answer:

1. `check`. It only reads. Compare the count with what Resend's console shows for the list.
2. `draft` with a package written for the purpose. Open the test copy in the reply mailbox; open the broadcast in Resend's console and see that it is a draft, with Resend's unsubscribe link in its foot.
3. `send` with a list that holds only the team's own addresses, and a fingerprint from step 2. Check that each address received it once, with a working opt-out link and the postal address.
4. Click the opt-out link from one of them. `check` must then count one more opted out.
5. Only then a real announcement, approved the usual way.

## What this tool cannot tell you

- **Whether a broadcast carries the headers mail apps use to show their own unsubscribe button.** Resend's documentation does not say. The opt-out link in the body is always there.
- **Whether the test copy looks exactly as a recipient's will.** Resend's documentation describes a test from its console but no way to send a test of a broadcast through its interface, so the test copy is sent as a single email of the same words with the placeholders filled. A recipient's first name is filled by Resend at send time.
- **Who opened it or clicked.** This pack sends; reading what happened after is not built.
- **That two machines cannot send the same draft at once.** Each reads that it is a draft before sending. Whether Resend refuses the second of two sends made in the same moment is not documented.

## Checked against the service's documentation

Read on 2026-12-02, in Resend's API reference (introduction, errors, send email, create, get, list, update, delete, send and cancel a broadcast, get a segment, list and update contacts, list and get domains, create an API key), its guides on idempotency keys, managing broadcasts, sending broadcasts with the API, handling unsubscribes, managing domains, the knowledge base page on unsubscribe links, and the page on moving from audiences to segments.

**Confirmed there:** the address of the API, the bearer key and that every request must carry a User-Agent; a default limit of ten requests a second for the whole team, answered with 429; that audiences are now called segments and a broadcast names its segment; that a broadcast is made as a draft unless send is set; that sending takes an optional time; the five states of a broadcast and what each allows (only a draft or a scheduled one can be deleted, only a queued or scheduled one cancelled, a sent one can have only its name changed, a cancelled one can never be sent); that only a broadcast made through the API can be sent through it; the fields a broadcast is read back with; that Resend handles opting out when its unsubscribe placeholder is in the email, and that an opted-out contact receives no broadcast; the contact's first-name placeholder with a fallback; the contacts list's paging and its unsubscribed field; the seven states of a domain; that idempotency keys are kept for 24 hours, apply to sending single emails and batches, and that the same key with the same request sends nothing twice; the two kinds of key.

**Not in the documentation:** whether a sending-only key may make and send broadcasts; whether broadcasts carry unsubscribe headers; a test send of a broadcast through the API; what the send of an already sent broadcast answers; whether two sends at once are refused.

**Seen in practice on the first project:** sending through Resend one email at a time, with a key held by the product's own server. Not broadcasts. See the pack's README, "What differs from what was run".

Nothing here has been run against a real account.
