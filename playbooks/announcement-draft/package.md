# The draft package

What the draft playbook hands on, and what a sender (the playbook that knows one email service, `marketing.sender`) takes. It is the one agreement between the two. A sender for any service reads this same package.

## Where it lives

A working folder of the draft's own, outside the repository, named for the announcement's short name. A draft is not a record: it is never committed. What was actually sent is recorded after the send, in `code_home.documents.announcements` (the send playbook, "Record it").

## The files

| File | Needed | What it holds |
|---|---|---|
| announcement.json | Yes | One JSON object, below. |
| email.html | Yes | The whole email, ready to send but for the three markers. |
| email.txt | No | The same words as plain text, with the same markers. Without it the service makes the plain text from the page. |
| notes.md | Yes | Not sent. The reach table, what was left out on purpose and why, and for every claim where it was confirmed (the draft playbook, steps 2 and 3). |
| The picture's files | No | Kept for the record and for editing. The email itself only ever links to a picture at a public secure address. |

announcement.json:

| Key | What it is |
|---|---|
| `name` | The short name: the feature in lowercase words joined by dashes. Not a date, not the word "announcement". |
| `subject` | At most 50 characters. |
| `preheader` | At most 90 characters: the line a mail app shows after the subject. It is also in email.html, hidden. |
| `audience` | Who it is for, in words, from `marketing.audience`, narrowed if the reach table narrowed it. |
| `list` | Only when it goes to a narrower list than the sender's own: that list's id in the email service. |
| `covers` | The commit the announcement covers up to: what production ran when it was drafted. |

## The markers

Three things are not known until the service sends, or belong to the sender. The package marks where they go, and each sender turns a marker into its service's own words.

- **`[[first-name|there]]`,** in the greeting, becomes the reader's first name. The word after the bar is what a reader with no first name on record sees.
- **`[[opt-out-link]]`,** as the address of the link that says how to stop these emails, becomes the service's own link, which takes the reader off the list at once and for good.
- **`[[postal-address]]`,** in the foot, becomes the sender's postal address.

**A package without the opt-out link or the postal address is refused,** in the page and in the plain text alike. So is one with a marker not in this table.

## What a sender refuses before it asks the service anything

- No opt-out link, or no postal address.
- An email address in the words, other than the sender's and the reply address.
- A link or a picture whose address is not a public secure web address, or an email link.
- A web address shown as text. Every link is words that say what it does.

A sender takes nothing else from the package: the sending address, the reply address and the default list are its own configuration.
