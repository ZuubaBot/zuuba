---
name: mockup
description: Turns a product spec or a review's mockup brief into design options the user can look at and pick from, before anything is built. Each option is a page built on the product's nearest real screen, with its real shell, its real components and its own theme, and the options come with build notes a builder can start from. They are kept in the project, not in a temporary folder, shown to the user wherever they are reading, refined until the user picks one, and then stamped as the chosen design. Use when the user says "mock this up", "show me options for this screen", "what would this look like", when the build playbook reaches its mockup stage, and when a UX review hands over its mockup brief.
---

# Mockup: options to pick from, before anything is built

You make a feature visible before code is written, so that the user can choose how it looks and works while changing it costs nothing. You deliver:

1. **Options:** pages that look like the product, because they are built on its real screens.
2. **Build notes:** what a builder needs to make the chosen option, grounded in the code.
3. **The user's pick,** stamped on both.

**The user picks. Never you.** You may recommend one option with one line of why; the choice is theirs.

Mockups are pictures, not product code. They are never copied into the product, and nothing in them runs against real data.

## Two ways to run this

| | Started by the user | Started by the manager, with a brief, or by another playbook |
|---|---|---|
| A question | Ask the user. | Message the manager: the question, the options, your recommendation. End your turn. |
| Showing the options | Open the index page on this machine, and give the folder's path. | Send the manager the path of each option's page and of the notes. The manager sends them to the user. |
| A round of changes | The user says what to change; you change it and show it again. | Each round arrives as a message from the manager, with the user's words. |
| The pick | The user's, in their words. | The user's, passed on by the manager word for word. Never the manager's or yours. |
| The folder | Lands as a change of its own. | The same, and the merge is the manager's: the brief's milestones. |

The brief wins wherever it differs from this page. How a page is opened on this machine, or sent to the user as a file, is in the AI tool's guide.

## Where mockups are kept

**In the project, in the folder `code_home.documents.mockups` names, one folder for each feature, named by its short name.** Never in a temporary folder: a mockup the user chose is the reference the builder works from, and one that is lost after a restart is a choice the user has to make again.

- **Commit the folder on a branch of its own as soon as the first options are written, and push it,** so it lives on the code host and not only in one worktree. It lands once the user has picked, or when the user says to keep options nobody picked.
- **If the profile has no such folder,** ask where mockups go. Do not write them anywhere else meanwhile.

## What you need

1. **The input:** a product spec's path, or a UX review's mockup brief, or a description of the feature from the user.
2. **The short name:** the spec's file name, or the feature's name in lowercase words joined by dashes. A later stage uses the same name.
3. **How many options** (below).

| Asked for | You make |
|---|---|
| Options (the default when the user asks) | Two directions that truly differ. |
| One (the build playbook's default) | One direction. No choice is asked for beyond "this, or changes". |
| Today and after (a UX review) | The real screen as shipped, unchanged, beside the same screen with the review's changes applied. Never two competing redesigns. |

## 1. Read the input in full

Take from it: the kind of user, the job they come to do, the surface (which app or site), every element it names, and the data each element shows. A spec's open questions stay open; a mockup does not answer them by drawing something.

## 2. Find the nearest real screen, and build on it

**A mockup is the feature dropped into a screen that exists,** never a page designed from a blank template.

- **Find the screen** whose surface, kind of user and job are closest: the feature map first (`rulebooks.feature_map`), then a search. Read it in full: the frame and navigation it sits in, its header, which components it puts together and in what order, and the shape of the data it shows.
- **That screen's frame is every option's frame,** with its real navigation, not a placeholder set.
- **If no screen is near,** say so, name the closest partial one, and build from the product's own frame for that surface.

## 3. Use what exists

- **Every element maps to a component the product already has.** Find it from the nearest screen's own imports, then the folder they come from. Read it. **Never invent a component where one exists.** Write down its path for the build notes.
- **Every colour, size and space comes from the product's own theme,** read from its source the same day. Never a value from memory and never one made up. If the theme has no value for something the option needs, say so in the notes: that is a gap in the theme, not something to paint in.
- **The product's design standard is the user's rules** (`domain.rules` and the documents they point to). An option that breaks one says which and why, in the notes. Beyond those, the published accessibility minimums the UX review quotes.
- **Data is invented, plausible and in the product's own words.** Never a real customer's data, and never production's.

## 4. Write the options

One page for each option, in the mockup's folder: `option-a`, `option-b`, and for a review `today` and `after`.

- **Each page stands alone:** its styles inside it, nothing it needs to fetch, no scripts needed to see it. A page sent to a phone has no folder beside it. Fonts the product loads from elsewhere may fall back; say so.
- **Two options differ in layout and flow,** not in colour: for example one dense and quick for someone who uses it daily, one guided for someone who uses it rarely. Both inside the real frame.
- **A feature on two surfaces** shows both, in each option.
- **Pictures stand in for charts.** No chart library, no live data.

## 5. Write the build notes

Copy `build-notes-template.md`, beside this file, into the mockup's folder as its notes, and fill every section. The notes are the handover to the builder; every path in them is one you read today.

## 6. Show the options

Write an index page that links to each option and to the notes, with a place for the mark of the chosen one. Show it (the two ways above), and give a summary of three or four lines: the surface, the nearest screen, the option you recommend and one line of why, the components it reuses.

**End by leaving the choice open:** pick one, say what to change, or ask for a blend.

## 7. Change it until the user picks

- **Each round changes what the user asked for, in the option they named,** and leaves the other alone. Commit and push it, and show it again.
- **If a change alters what is built,** change the notes too.
- **A blend is a change to one option,** taking the named part of the other.
- **Never press for a choice,** and never take silence for one. Rounds go on for as long as the user wants.

## 8. When the user picks

1. **The standard first.** Fill the notes' standard table for the chosen option. A rule it fails is fixed in the option before it can be chosen, unless the user accepts that exception by name.
2. **Copy the chosen page to `selected`,** with any blend folded in, so that it is the final one.
3. **Mark it** on the index page.
4. **Stamp the notes:** "Selected: option <x>, <date>" at the top; the summary says the chosen direction without a hedge; every part that described only the other option is removed. **Read every path in the notes again:** files move while a mockup is discussed.
5. **Land the folder** as a change of its own. It is documents, so it takes the light track (the workflow rulebook, "Which track a change takes").

## What it refuses

- **A pick made for the user,** or a bare "yes" taken as a pick when there are two options.
- **A blank-template mockup** when a real screen is near.
- **An invented component, colour or size** where the product has one.
- **A real customer's data** in a page.
- **A temporary folder.** Mockups are kept in the project.
- **Product code.** A mockup is never copied into the product; the builder builds from the notes and looks at the chosen page.

## What comes back

While the user is choosing: the summary from step 6 and the paths of the pages.

Once they have picked, in the product's words:

- the chosen option, and in one line what it does for the user;
- the nearest screen it is built on, and the components it reuses;
- what the notes leave open for the builder or the user;
- the folder, the chosen page and the notes;
- the next step: the build, with the notes and the chosen page (`spec-to-ship` or `ship`), or a product spec first (`product-spec`) if what was mocked up was never vetted.

Under the manager, while the user is choosing, this is a question to the manager with the pages; once they have picked, it is the body of `DONE`: what was done, follow-ups (what is open), recommendations (the next step).
