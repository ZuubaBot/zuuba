# Support tickets: the default spec

This is the support system Zuuba proposes to a project that has none. It is a product spec: what to build and why, with no code. It was written from running a system like it inside a live product, and most of its rules are there because the first version did without them.

A project makes this spec its own before anything is built ("Choices the project makes").

## Who it is for

- **A customer.** Someone signed in to the product who is stuck, has found something broken, or has a question or an idea. They were in the middle of something else, and they are often on a phone.
- **The people who answer.** At first the founder; later one or two people. They answer between other work. This is not a support department.
- **Zuuba's on-call hat.** It reads tickets on a schedule and routes each one. It reads and never answers.

## The problems it solves

1. **A stuck customer has no sure place to say so.** They write to whoever they know, or they leave.
2. **A fault arrives as one person's message in one inbox,** with no picture and no record of what the customer was doing.
3. **The customer never learns what became of it.** An answer by email alone is easy to miss, and there is nowhere to look it up.
4. **Nobody can see that five customers hit the same thing.**

## What a customer can do

1. **Open a ticket from inside the product,** on every surface the product has. A ticket has a kind (something is not working, a question, an idea, something else), a short subject and what happened in the customer's own words.
2. **Attach more than one file.** People need the screen before, the error and the document it was about. They learn the limits before they choose a file, not after they send.
3. **Attach a photo straight from a phone,** without knowing what a file format is. A photo the product cannot turn into a common format is left off with a message, never sent under a wrong label.
4. **Open a ticket from the place where something went wrong.** A screen that can fail offers a way to tell the team from there, and fills in what that screen knows: what was being done, to which record, with what result. The customer adds a note, sees what will be sent, and sends.
5. **Know it arrived,** as soon as it is saved.
6. **See their own tickets** in one list: the subject, open or closed, the first lines of the latest answer, and a mark on any ticket with an answer they have not read.
7. **Read the whole conversation in the product:** what they wrote, their files, every answer in order.
8. **Be told about each answer,** and about the close, by the notices the product already sends and by email. Opening the ticket clears the mark.
9. **Reply while the ticket is open.** A reply puts the ticket back in front of the team.
10. **Read a closed ticket,** but not add to it. More help is a new ticket.

## What the people who answer can do

1. **See every open ticket in one list,** the longest wait first: who sent it, its kind, its subject, whether it has files, and whether it waits on the team or on the customer.
2. **Be told when a ticket arrives,** in the place the team already reads. The notice says who sent it, its kind and its subject, and leads to the ticket.
3. **Open a ticket and find everything needed to help:** the conversation; the files, with pictures shown in place; who the customer is in the product's own terms, with a way through to their account; where the ticket was sent from and on which version of the app.
4. **Answer, as many times as it takes,** with simple formatting (bold, lists, links) and a look at the answer as the customer will see it.
5. **Close with a last message.** A ticket cannot be closed without one: the closing message is the customer's answer.
6. **Reach one ticket by a link,** from the notice or from the customer's account.

## What Zuuba needs in order to read tickets

Zuuba reads through a reader: written steps that list tickets and change nothing. Whatever is built must be able to give a reader this, for each ticket:

| What | Why the reader needs it |
|---|---|
| An id that never changes | So that a work item can name the ticket without naming the customer. |
| When it was opened, and when it last changed | To read only what is new, and to say how long someone has waited. |
| Its state | See below. |
| Its kind, as the customer chose it | A first sort. The reader does not trust it: a "question" is often a fault. |
| How it was opened: typed by the customer, sent from a screen that failed, or made by the product itself | Tickets the product makes are not customers asking for help, and are counted apart. |
| The subject and every message in order, each with its time and which side wrote it | To judge what is being asked. |
| How many files, with each one's name and type | Enough to know a picture exists. The files themselves are not read. |
| The customer as a reference that is not a name or a contact detail, with what kind of customer they are | To tell two tickets from one person from one ticket each from two people. |
| Whether the account is the team's own or a test account | Those are left out of every count. |
| The surface and the version it was sent from | To set it beside a release, or an error from the same hour. |

**Three states and no others.** Open and waiting on the team. Open and waiting on the customer. Closed, with the day and the closing message. Which side is waiting follows from who wrote last, and the system says it outright: a reader must never have to work it out from the text.

**One question a reader asks:** every ticket opened or changed since a given moment.

**Reading leaves no trace.** It does not clear the customer's unread mark, does not change a state and does not send a notice. The reader's access can only read, and only tickets. How that access is given is for the project's plan to choose.

## What it must never do

1. **Show a customer anyone else's ticket.** A customer sees only the tickets they opened: not a colleague's, not their organisation's. Asked for a ticket that is not theirs, the product answers exactly as it does for one that does not exist.
2. **Let answering be a side effect of another role.** Seeing every customer's ticket is a permission given to named people.
3. **Make a file public.** Files are kept privately. A link to one works for a short time and is made fresh each time the ticket is opened. A notice may carry a link but never promises how long it lasts. The ticket itself is the way back to the file.
4. **Trust a file's name.** What a file is, is decided from its contents. What is not allowed is refused.
5. **Save half a ticket.** A ticket and all its files are saved together or not at all. One refused file refuses the whole ticket, with a message that names the file. No ticket ever points at a file that was not stored.
6. **Make the customer wait on a notice.** The customer is told the ticket is in as soon as it is saved. Telling the team comes after, and may fail without the customer seeing an error. A customer left watching a spinner sends the same ticket twice.
7. **Undo an answer because a notice failed.** A saved answer stays saved. The failed notice is recorded where production errors are read.
8. **Send a customer words that nobody on the team wrote.** No automatic answers and none written by a model. Zuuba may draft an answer for the user. It never sends one.
9. **Put what a customer wrote into logs, usage tools or error reports.** Record that a ticket was opened, its id and its kind. Nothing a customer typed or attached.
10. **Keep a customer's tickets once their account is deleted.** The tickets and files go with the account. When someone who answered leaves, the tickets they answered stay.
11. **Lock out an older version of the app.** A customer who has not updated can still open a ticket and read its answers.

## Left out on purpose

| Left out | Why |
|---|---|
| Live chat | It needs someone present. Tickets work for a team of one who answers between other work. |
| Assigning tickets, queues, priorities, timers on answers | These are for a team of several. For one or two people the list, longest wait first, is the queue. |
| Opening a closed ticket again | It is a second set of states to get wrong. A new ticket is simpler, and Zuuba's reading puts tickets about one thing together. |
| Tickets from people who are not signed in, and email turned into tickets | Nobody knows who is asking, and it invites junk. A contact address covers it. |
| Sharing tickets inside a customer's organisation | Who may see what inside a customer's business is a rule of each product. |
| Ready-made answers, a help centre, scores for how the answer went | Worth having later. None is needed to answer a customer well. |
| Answers written or sent by AI | A message to a customer always has a person behind it. |
| Search and reports over old tickets | Zuuba's reading does the counting. |

## Choices the project makes

These are facts of one project, so the project's own product spec settles them:

- The words for each kind of ticket; which of the product's roles may open one; who answers.
- The limits: how many files, how large, which kinds, how long a message. **Whatever they are, each limit is written in one place that every surface and the server share,** and the customer is told before choosing.
- Where the team's notice goes, and which of the product's notices tell the customer.
- How long tickets and files are kept.
- How the reader is let in.

## How to tell it works

Each line can be shown by a test, or by QA on every surface the product has.

1. A customer opens a ticket with several files from each surface and sees it at once in their own list, open.
2. With the team's notice switched off, the customer is still told the ticket is in, as fast as usual, and the ticket is in the team's list.
3. A file over a limit, or of a kind not allowed, is refused with a message that names it, and nothing is saved: no ticket appears without the file.
4. A file named as a picture whose contents are something else is refused.
5. A photo taken with a phone's camera attaches, and the team sees it as a picture.
6. One customer asking for another's ticket by its id gets the same answer as for an id that does not exist. The same holds for its files.
7. A file's link, kept and tried again after its short life, no longer opens. Opening the ticket again gives a link that does.
8. The team answers: the customer is told, the mark shows on their list, and opening the ticket clears it. With the notice switched off, the answer is still saved and shown.
9. The customer replies: the ticket shows as waiting on the team.
10. Closing with no message is refused. After a close with one, the customer is told, reads the message, cannot add to the ticket, and can open a new one.
11. A ticket sent from a screen that failed carries what that screen knew, without the customer typing it.
12. A version of the app one release old can still open a ticket and read the answers.
13. The reader lists every ticket changed since a given moment with everything in the table above, and a test account's ticket is marked as one. When it tries to write, it is refused. After it has read, the customer's unread mark and the team's list are as they were.
14. Nothing a customer typed or attached appears in the logs, usage events or error reports made during these checks.
15. Deleting a customer's account removes their tickets and their files.
