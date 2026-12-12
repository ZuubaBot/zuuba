# 0039: Announcements to customers, drafted and sent

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that brought the first project's announcement skills into Zuuba.

**Nothing in it has been run against a real email service.** The pack is tested against a stand-in for the service, written from its current documentation.

## Decision

1. **Two playbooks, one for each route the profile already has:** `announcement-draft` (`routing.procedures`, `announcement_draft`) and `announcement-send` (`announcement_send`). Neither names an email service.
2. **The email service is reached through a sender,** as a usage tool is reached through a reader: a playbook that knows one service, with a tool beside it that keeps the guards. The profile names it (proposed: `marketing.sender`). With none, Zuuba drafts and the user sends by hand.
3. **The email pack's one supported choice is Resend, through its broadcasts** (`packs/email/send-resend/`). A broadcast goes to a list the service holds, which carries the opt-out link and keeps who opted out. Zuuba never holds the list and writes no product code for opting out.
4. **The draft and the sender agree on one package** (`playbooks/announcement-draft/package.md`): a page, an optional plain text, a file of facts and the notes, with three markers the sender fills: the reader's first name, the opt-out link, the postal address.
5. **An approval is of a fingerprint:** the words, the sender, the reply address and the list, as the service holds them. The send checks it, and checks that the list holds no more people than were approved. Fewer is fine.
6. **The test copy comes before the approval.** The sender prints a fingerprint only after a test copy of that exact draft reached the team's own reply mailbox. Every edit is a new test copy and a new fingerprint.
7. **One approval, one send.** A draft that left the draft state is never sent again, and an outcome nobody knows is treated as sent.
8. **Every announcement carries the opt-out link, the sender's postal address and a reply address a person reads,** and the sender refuses a draft without them. Replies that ask to stop are honoured the same day.
9. **What went out is recorded in the project's repository,** one file per announcement (proposed: `code_home.documents.announcements`). The next draft starts from it.
10. **The draft applies a stricter test than release notes:** a feature goes in only if every reader on the list can open it now (live, switched on for them, allowed to them, reaching them). Default to leaving out, and say what was left out.

## Why

- **Stack-free playbooks and a sender:** the same seam as readers (`0010-readers.md`). The rules for what may reach a customer are every project's; how one service is asked is one tool's.
- **Broadcasts, not one email at a time:** the first project sent one by one from its own server, which held the list, an opt-out page, an opt-out list and a record of each delivery so that a re-run never mailed anyone twice. Every one of those is product code or a customer's data on the manager's machine. A broadcast gets the same guarantees from the service: the list and the opt-outs live there, and one send is one request whose state the service keeps.
- **A fingerprint:** the approver is usually on a phone and the send may run hours later on another machine. A word alone cannot say which version was approved. A fingerprint the tool checks can.
- **The test before the approval:** the first project's rule was "never skip the test send because the preview looked fine: the preview does not exercise the transport, the reply address or the opt-out". Putting it before the approval means the approver has seen the real email, and building it into the only step that gives a fingerprint means nobody can skip it.
- **Unknown is sent:** a duplicate reaches every customer and cannot be recalled; a miss means one feature was not heard about. The first project chose at most once for the same reason.
- **The postal address always:** the United States' rules for commercial email ask for one, and say that writing to existing customers does not make a message exempt (Federal Trade Commission, CAN-SPAM compliance guide, read 2026-12-02). The first project's product updates carried none. Whether an announcement counts as commercial is a legal question; carrying the address is the side that is never wrong.
- **A record in the repository:** the repo is the memory. The first project read its history of announcements from its own database to find where the next one starts and what readers were already told.

## Verified before designing

Resend's current documentation, read 2026-12-02: listed on `packs/email/send-resend/SKILL.md`, "Checked against the service's documentation". What changed the design: audiences are now segments; a broadcast is a draft until sent, and once sent only its name can change; a cancelled broadcast can never be sent; Resend handles opting out when its placeholder is in the email; idempotency keys exist for single emails and not for broadcasts.

## Not verified

- Whether a key that can only send emails may make and send broadcasts. If not, the pack needs a full key, which could also change the list and the domains; the tool never does, and the page says so to the user.
- Whether broadcasts carry the headers mail apps use for their own unsubscribe button.
- A test of a broadcast sent through the interface: not documented, so the test copy is a single email of the same words.
- What sending an already sent broadcast answers, and whether two sends at the same moment are both refused but one.

## Left to later steps

- **A real run,** in the order the sender's page gives.
- **The profile settings** `marketing.sender` and `code_home.documents.announcements`, and the default route for the two announcement procedures.
- **Topics,** Resend's way for readers to choose which kinds of email they get. Not used: an announcement goes to every subscribed person on its list.
- **What happened after:** opens, clicks, bounces and complaints. A reader of the email service, if a hat comes to need it.
- **A sender for a product that sends its own announcements,** as the first project does. That project keeps its own send playbook and routes to it.
