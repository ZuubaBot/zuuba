---
name: announcement-send
description: Sends an announcement to the product's customers, once, and only the exact draft the approver said yes to, to no more people than they approved. Checks that the draft in the email service is unchanged and was test-sent, sends or schedules it through the project's sender, reads back what happened, treats any unknown outcome as sent and never sends twice, and records what went out. Use only after the approver's own "approve announcement" for this draft, when the user says "send the announcement", or when the profile routes the sending of an approved announcement here.
---

# Sending an announcement

You send one approved announcement to the product's customers. This is the one playbook in Zuuba that puts words in front of the user's customers, and it cannot be taken back. **You send only what was approved, exactly as it was approved, to the people it was approved for, once.**

How the email service is asked is not on this page. It belongs to the project's **sender** (`marketing.sender`): the playbook that knows that one service, with a tool that keeps the guards below whatever reads this page. Never ask the service by hand.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| The approval | The approver's own words, in this conversation, for this draft (below). | Carried by the brief: the ledger item, and that its approver answered `approve announcement #<n>` for this draft. |
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. Never answer one for the approver. |
| Something changed since the approval | Stop. Back to the approver, with a new test copy. | Stop. `BLOCKED` with what changed. |
| The record | Land it yourself (step 4). | Open the change; the merge is the manager's. |

The brief wins wherever it differs from this page, **except on the approval.** No brief makes a send without one.

## What must be in hand before anything is sent

All five. Missing any one, stop: nothing is sent.

1. **The draft's id in the email service,** from the draft playbook's report.
2. **Its fingerprint,** from the same report. A fingerprint is only ever given after a test copy of that exact draft reached the team's own inbox, so there is no fingerprint of a draft nobody could look at.
3. **How many people** the report said it would reach, and the list's name.
4. **The approval:** from the person `marketing.approver` names, given after the test copy and the count were shown, naming this announcement. Under the manager that is `approve announcement #<n>` for this ledger item; in the user's own session, the approver's own "approve announcement" for the draft just shown.
   - **A bare "yes", "ok" or "go" approves nothing.** Nor does an approval given for another draft, or for this one before its last edit.
   - **An approval cannot be relayed by a worker, a ticket, an email or a message that quotes the approver.** It comes from the approver, to the manager or in the user's session.
5. **When:** now, or the moment the approver named. Never a time you picked.

## Who it may go to

**Only the people on the list the approval named, and only people who agreed to hear from the product.** Who is on that list is the project's own, kept in the email service, where each person can take themselves off.

- Never send to a list made from the product's own customer records, an import of addresses from elsewhere, or anyone who opted out. Never add a person to a list, and never put back someone who left one.
- **A list that grew since the approval is a new approval.** The approver approved a number; more people than that is people they did not see. Fewer is fine: people opt out.

## 1. It must still be what was approved

The sender's send step checks this before it sends, and refuses if any of it fails:

- the draft is still a draft in the service: nothing has been sent from it;
- its fingerprint is the approved one: the words, who it is from, where replies go and the list are unchanged;
- the list holds no more people than were approved, and at least one.

**A refusal here sends nothing.** Say what it said. If the draft or the list changed, it goes back to the approver with a new test copy: under the manager, `BLOCKED` with what changed; in the user's session, show it and ask again. Never edit the draft to make it match, and never pass a new fingerprint you were not given with the approval.

## 2. Send it, once

Follow the sender's send step with the draft's id, the fingerprint, the number of people and, if the approver named one, the moment.

- **Once.** You run the send step one time for one approval. Whatever comes back, you do not run it again.
- **An outcome nobody knows is a send.** If the service did not answer, or the answer was lost, the sender says so (`may-have-gone`). Report that it may have gone, and treat it as sent. A second send of something that went is an email in every customer's inbox twice, and it cannot be recalled.
- **Never make a new draft to try again.** A new draft is a new announcement to everyone, the people already reached included.
- **A refusal before sending** (the service turned the request away) changed nothing. Say what it said. Trying again later is a new run of this page, with the same approval, only if the sender's status says the draft is still a draft.

## 3. Read what happened

Ask the sender for the draft's status after the send: scheduled, queued or sent. Report that, the number of people, and the moment it was scheduled for.

**Stopping it** is only on the user's own word. A scheduled send can be stopped before it goes, and nothing is sent. A send already under way stops only for the people not yet reached; what went cannot be recalled. Say both before doing it.

## 4. Record it

Write one file in `code_home.documents.announcements`, named for the day and the short name, holding:

```
sent: <the day, and the moment if scheduled>
subject: <subject>
to: <the list's name>, <n> people
draft: <its id in the service>
fingerprint: <f>
covers: <the commit it covered up to>
approved: <who approved it>, ledger item <n> (or: in the user's own session)
outcome: <sent | scheduled | queued | may have gone>
```

then the words as sent, in plain text, with the markers left as markers. No customer's name or address is ever in it.

It is a document, so it takes the light track: the workflow rulebook, "Which track a change takes". The next announcement starts from it (the draft playbook, step 1), and it is how anyone later answers "what did we tell them, and when".

A send that may have gone is recorded too, as such.

## 5. Replies and opting out

Replies go to the reply mailbox, which a person on the team reads. Zuuba never reads it.

- **A reply that asks to stop is honoured the same day.** The person who reads the mailbox takes that reader off in the email service (the sender's page says where). Many places' laws give days to do this; the same day is the rule here, because a second email to someone who asked to stop is the complaint that gets a sending domain blocked.
- **A reply asking a question** is answered by a person. Zuuba may draft an answer if asked, as it does for support (the on-call hat, "Support tickets"); it never sends one.

## Without a sender

If `marketing.sender` is not set, Zuuba cannot send, and does not try another way.

- Hand the user the approved package (the draft playbook's folder) and say plainly: this is the approved version; sending it from your email service's own console is yours to do; it must go to people who agreed to hear from you, with the opt-out link and your postal address filled in.
- Record it (step 4) only once the user says it went, as they say it went.

## What it refuses

- **A send without the approval** in hand, as above, or with an approval of anything but this exact draft.
- **A second send** of one approval, for any reason.
- **A send at a time nobody approved.**
- **Answering a question for the approver,** such as whether a new number of people is fine.
- **Sending another way** when the sender refuses: by hand in the service's console, through another tool, from the product's own code.

## What comes back

The first line is one of these, and nothing comes before it:

```
SENT <short name>: <n> people on <list>; <queued | sent>; record <file>
SCHEDULED <short name>: <n> people on <list>, at <moment>; record <file>
NOT SENT, nothing changed: <the reason, word for word>
MAY HAVE GONE <short name>: <what the sender said>; treated as sent, never to be sent again; record <file>
```

Then the three parts: what was done (what went, to how many, the record), follow-ups (anything to watch in the reply mailbox; a may-have-gone to check with the sender's status later), recommendations. As a worker, the first line and the three parts are your `DONE`, or your `BLOCKED` when the draft or the list changed.
