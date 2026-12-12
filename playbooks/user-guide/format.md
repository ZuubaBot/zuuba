# How a guide page is laid out

This is the shape `guide_check.py` reads and the shape a new page takes. A project whose guide already has a shape of its own keeps it: it adds only the two keys the check needs (`id` and the watch list), and its own rules (`guide.rules`) say the rest.

## One page, one job

A page answers one question a user asks: "how do I ...". It is one Markdown file under the guide's folder (`guide.pages`). Sub-folders are the project's choice: by kind of user, by part of the product, or none.

A Markdown file with no front matter is not a page. The folder's README and any index are left alone.

## The front matter

```
---
id: set-up-payments
title: Take payments in your shop
summary: Connect a card reader and take your first payment.
watch: ["app/screens/payments/**", "server/routes/payments.*"]
questions: ["How do I take a card payment", "Can customers pay by card"]
keywords: [card, payment, reader, checkout]
related: [refund-a-payment]
---
```

| Key | Needed | What it is |
|---|---|---|
| `id` | Yes | A name for the page that never changes, in lowercase words joined by dashes. Unique across the guide. Help videos name their page by it. |
| `title` | Yes | The job, as the user would say it: "Take payments in your shop", not "Payments module". |
| `summary` | No | One sentence: what the user gets done. |
| `watch` | No, but a page without one is never found by the check | The files whose change means the page must be read again: the screens its steps describe, and the server code behind them. Written as git's patterns. Every pattern must match a file in the repository. |
| `questions` | No | The questions people really ask that this page answers, in their words. A search or a help assistant matches on them. |
| `keywords` | No | Other words people use for the job. |
| `related` | No | The ids of pages a reader may want next. |

Values are plain, or quoted when they hold a colon followed by a space or start with a symbol. Lists are written `[a, b]` or as lines starting `  - `. The project's own rules may add keys of their own; the check ignores keys it does not use.

## The body

```
Connect a card reader and take your first payment.

## Step 1: Open payments
Open **Settings**, then **Payments**.

## Step 2: Connect the reader
Turn the reader on and tap **Connect reader**.

## Good to know
- A reader stays connected until you sign out.
```

- **One or two sentences** that say what the reader will get done.
- **Numbered steps,** `## Step 1: ...`, `## Step 2: ...`, in order: three to six of them, each at most two short sentences.
- **The first step opens the screen where the job is done.**
- **On-screen words in bold, exactly as the screen shows them.**
- **Everything that is not a step goes last,** under `## Good to know`.
- **A page that explains something** (what a report means) opens the screen as Step 1, then uses short sections of bullet points.

## The trailer that excuses a page

When a change touches a page's watched files and nothing a user sees or does has changed, a commit in the change says so, on a line of its own at the end of its message:

```
Guide-Unchanged: set-up-payments -- the screen was split in two; nothing on it moved
```

The id, a dash, and the reason. A reason is needed; a line without one does not count.
