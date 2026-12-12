---
name: announcement-draft
description: Drafts an email that tells the product's customers about something new they can use. Works out what has reached them since the last announcement, leaves out whatever a reader could not open, grounds every claim in the product itself, writes one short email with its exact on-screen words and one call to action, and puts it in front of the approver with a test copy in the team's own inbox. It sends nothing to a customer. Use when the user says "announce this", "email our customers about", "write a launch email" or "product update email", and when the profile routes the drafting of an announcement here.
---

# Drafting an announcement

You write one email that tells the product's customers about something new they can use now. **You send nothing to a customer.** The furthest you go is a draft in the email service and a test copy in the team's own inbox. Sending is the announcement send playbook's, and only after the approver has said yes to this exact draft.

The reader is busy and reading on a phone. Every choice below is about being understood in ten seconds, and being trusted enough to click. A reader who clicks and cannot find what the email promised trusts the next one less.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief |
|---|---|---|
| Which changes | Ask only if two readings are possible. | The brief says: usually the release that just landed. |
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| The approval | Show the draft (step 9) and wait for the approver's word. | Not yours to ask for. `DONE` with step 9's lines; the manager asks the approver. |
| Edits | Make them and run step 8 and 9 again. | They come back as your next message. The same. |

The brief wins wherever it differs from this page.

## Who reads it

The product's customers, as `marketing.audience` names them, and nobody else. `domain.market` says who they are and what they do all day. Write for them, not for the team: what they can now do, in the words they use. If the business has rules about wording, about its look, or about what may be announced, they are in `domain.rules`: read each one that bears on this, with its source.

## 1. What is new since the last announcement

- **The range:** from the commit the newest record in `code_home.documents.announcements` covers, to what production runs now (`release.commands.running`). With no record yet, the release the brief names, or the newest release record (a tag that starts with `release.tag_prefix`).
- **Gather and translate the way the release notes playbook does:** its "Step 2: gather" and "Step 3: leave out, keep, translate". If release notes were already written for this range, start from them. Every line there is a candidate, not yet an announcement.
- **Read the records of earlier announcements.** A feature readers were already told about is not news to them. Never write as if it were.
- **Count this week's records.** If `marketing.max_per_week` have already gone, say so before you draft: the user may still want it, for next week.
- Say in one line what you settled on: "Since <the last announcement>: 9 changes, 3 a reader can see, 1 worth an email."

**One announcement, one idea.** An email about the one change that matters most beats a list of six. If two changes are one idea to a reader, they are one announcement.

## 2. Can every reader open it?

This is the point of the step, and it is stricter than release notes: notes go to a crowd, this goes to a named person who will click. **Default to leaving out.** Anything you cannot prove is left out and named, so the user can overrule you. An announcement that never went costs nothing; one that points a customer at a screen they cannot open costs a support request and some trust.

For each candidate, four questions. Read each answer; never recall one.

| Ask | Proven by |
|---|---|
| **Is it live?** | Its commit is in what `release.commands.running` prints. A change to stored data it needs has been applied. |
| **Is it switched on** for these readers? | The switch read in production, by whatever the project's instructions say reads it. Off for everyone: leave it out. On for some: that is a narrower list (below), never a yes for all. |
| **May these readers use it?** | What their plan, their role or their account allows, read from the code that decides. A feature some readers may not use is a narrower list, or is left out. |
| **Does it reach them?** | The playbook for what a release touches, "The mobile apps". A feature that needs a store build either waits, or the email says plainly to update the app first. An update sent straight to installed apps reaches only some versions: say so, or leave it out. |

- **A narrower list** is a list in the email service that holds only the readers who can open it. Use one only if it exists and you can say who is on it. Name it in the package (`list`, in `package.md`). Never split readers by something you cannot check for each of them; nothing records which version of an app a person has installed.
- **Put the answers in a table in notes.md:** the change, live, switched on, who may use it, how it reaches them, the verdict. It is the user's record of why something was or was not said. Do not skip it because the answers look obvious.

## 3. Ground every claim

From the product itself, never from memory and never from the change's title:

- **What it does,** as behaviour a reader sees. Read the screen and the code behind it.
- **The exact words on the screen:** buttons, menu names, the names of switches. Find each label in the code and quote it exactly, in bold. "Tap **Snap the slip**" helps only if that is what the button says.
- **What a reader must do to turn it on,** and who in their team must do it.
- **The page the button opens:** the exact page that does the thing, never the home page. Take the product's public address from its instructions (`rulebooks.project_instructions`) or its system map (`rulebooks.system_map`), and the page from the code. If you cannot find it, the button goes to the nearest page you can prove, and you say so.

Leave out anything you could not confirm, and name it in "left out on purpose".

## 4. Write it

In this order and this size:

1. **Subject:** at most 50 characters. The outcome, not the feature's name.
2. **Preheader:** at most 90 characters. The second fact the subject had no room for.
3. **Headline:** three to eight words, if there is a picture.
4. **Opening:** two sentences. A moment every reader recognises, then the fix.
5. **Two or three short blocks:** a heading and up to three one-line points each.
6. **Turning it on:** up to three numbered steps, in the screen's own words.
7. **One call to action,** then one line inviting a reply.

**The body is 120 to 220 words.** Over that, cut adjectives and merge points. Never cut a step a reader needs to turn it on.

- **Speak to "you",** the reader. Short sentences. Numbers over adjectives. Calm and sure, never hype: no "revolutionary", "game-changing", "seamless", "magic" or "unlock", no exclamation marks, no emoji.
- **No internal words:** the release notes playbook's "Translate" rules hold here too.
- **Nobody else's brand:** no other company's name, logo or product names unless `domain.rules` allows it. Say what the thing is ("online orders"), not whose it is.
- **Nothing that is not true for every reader on the list.** Not "now included in your plan" to a reader whose plan does not include it.

## 5. Links

- **Every link is words that say what it does.** The main one is a button with a verb: **Set up shared notes**. An inline link holds the whole action: "On a computer, **click here to set up shared notes**". Never "click here" alone, and never a web address shown as text.
- **Secure web addresses and email links only.** Anything else may be stripped on the way, and the link silently becomes plain text.
- **The opt-out link and the postal address** are markers the sender fills (`package.md`, "The markers"). Never write one of your own.

## 6. A picture, if the project can make one

A picture is optional. An announcement without one is better than one with a bad one.

- **Only if** the project has a way to draw one and a public place it serves files from, both named in its instructions. A picture on this machine cannot be put in an email. Without both, send without one and say so.
- **Size:** made at twice 1200 by 630, put in the email at 600 wide. Everything in it shows at half size there: the headline must still read on a phone, and anything a reader needs to get the point must too.
- **One idea.** The headline with one word in the accent colour, and a simple picture of the feature using the screen's real labels. If the picture needs a paragraph to explain, simplify it.
- **The product's own look,** from `domain.rules` and its sources: its colours, its type, its logo used as given and never redrawn.
- **Invented examples only.** Every name, figure and order in the picture is made up and believable. Never a real customer's name and never a figure shown as a result the product achieved.
- **Look at it** before using it: nothing cut off, nothing overlapping, no line running through a label, no text wrapping where it should not, the right type and not a fallback.
- **Its file name says what it is:** the product, the feature, the role and the size, such as `<product>-<short-name>-hero-1200x630.jpg`. Files uploaded to other tools are found by their names alone.

## 7. Build the package

Copy email.html, beside this page, into a working folder of the draft's own, and fill it. Write the rest of the package as `package.md` says: the file of facts, the plain text if you write one, and the notes.

- Keep the three markers exactly as they are.
- Fill the foot's "why you get this" with a line that is true for every reader on the list.

## 8. Check it

- **Count the characters** of the subject and the preheader with a command. Never estimate.
- **Count the words** of the body with a command.
- **No web address shown as text,** anywhere in the page.
- **Nothing private leaves this machine.** The draft goes to the email service and to the approver's phone. It holds no customer's name, email address, account or figures, and nothing read from production's data: every example is invented. It holds no key, no internal address and no name of a switch.
- **Look at it,** if the machine can show you the page: the picture lines up with the card, the button reads clearly, the steps are the screen's own words.

## 9. Put it in front of the approver

**With a sender** (`marketing.sender`, the playbook that knows the project's email service): follow its draft step with this package. It refuses a package without the opt-out link or the postal address, puts the email in the service as a draft that is not sent, mails a test copy to the team's own reply mailbox, and gives back:

- the draft's id in the service;
- its **fingerprint**: what the approval will be of, and what the send will check;
- the list it goes to, and how many people on it would receive it.

Every edit after that is a new version of the same draft: run the sender's draft step again on it. It gives a new test copy and a new fingerprint, and the old approval, if there was one, no longer counts.

**Without a sender,** say so. The approver sees the page itself instead of a test copy, and the user sends it by hand from their email service's own console, if they choose to, after approving it. Sending it by hand is the user's act, never a worker's.

**Then, in the user's own session:** show the subject, the preheader, the opening lines, where the test copy went, the list and how many people, the fingerprint, and "left out on purpose". End with: "Reply: approve announcement, or tell me what to change." The send playbook takes it from there, and only on that word from the approver named in `marketing.approver`.

**Under the manager:** this is your `DONE`, in the same lines. The manager reviews it and asks the approver. Never message the approver yourself, and never mark a draft approved.

## What it refuses

- **Sending to a customer,** for any reason. Not a "quick" send to one, not a test to a customer's address.
- **A feature a reader cannot open.** Default to leaving it out.
- **A claim nobody checked.** Every line stands on the product as it is in production.
- **A customer's data in the draft or the picture.**
- **Getting round a refusal** of the sender. Mend the draft instead.

## What comes back

```
Since <the last announcement>: <n> changes; announcing <the one idea>
Subject (<n> of 50): <subject>
Preheader (<n> of 90): <preheader>
<the opening two sentences>
To: <the list>, <n> people. Test copy: <where it went>. Draft <id>, fingerprint <f>
Left out on purpose: <each, with why; or nothing>
```

Then the reach table from notes.md. As a worker, this is your `DONE`, followed by the three parts: what was done, follow-ups (what was left out and could be announced later), recommendations (when to send it, and to whom).
