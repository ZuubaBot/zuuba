# 0036: A mockup playbook ships, and mockups are kept in the project

Decided 2026-12-02, on the owner's word that the first project's skills belong in Zuuba, by the work that brought the source product's mockup skill into Zuuba. It fills in what `0014-local-changes-and-mockup.md` left to later steps ("a general mockup playbook"), on the owner's word that the source's skills belong in Zuuba.

## Decision

1. **`mockup` ships as a playbook.** It turns a spec or a review's mockup brief into options built on the product's nearest real screen, with build notes, and stamps the user's pick. `build` and `ux-review` already hand over to "the project's mockup playbook, if `routing.orders` has one"; the default profile routes to this one.
2. **Mockups are kept in the project, in a folder the profile names: `code_home.documents.mockups`.** They are committed and pushed as soon as the first options exist, and land once the user has picked. Never a temporary folder.
3. **The playbook needs no setting for the theme, the components or the design standard.** The components are found from the nearest real screen's own imports; the theme is read from its source on the day, as the UX review already does; the design standard is `domain.rules`.
4. **Each option is one page that stands alone,** with its styles inside it and nothing to fetch, so it can be sent to a phone as a file. Showing it is the AI tool guide's business: in the user's own session it is opened on the machine; under the manager the worker hands the pages to the manager, which sends them over the chat channel.
5. **The user picks, always.** The pick is stamped on the notes and the chosen page; every path in the notes is read again then.
6. **Three kinds of run:** two options, one (the build playbook's default), or today and after (the UX review's).

## Why

- **Kept in the project.** The source wrote mockups to a temporary folder. The chosen one is the builder's reference; losing it means asking the user to choose again.
- **No setting for the theme or the components.** `0014` held the playbook back until the profile could say where they are. A pointer to a component catalogue would be one more document to drift; the nearest screen's imports are always current, and that is how the source's own catalogue was meant to be used ("find the nearest screen first").
- **Pages that stand alone.** `0014`'s other condition was a way to show a page to a user reading on a phone. The chat channel can already carry a file (the AI tool's guide); a page with nothing beside it is the one kind that opens there.
- **What the source's mockup rested on stays behind:** its colours, its catalogue of components, its frames and its brand. Only the method comes across.

## Not verified

- **How a phone's chat app shows an HTML file sent as an attachment.** The guide says a file can be attached; whether it opens as a page, or only as a download, was not tried.

## Left to later steps

- **The setting.** `code_home.documents.mockups` is proposed, not in the format yet.
- **A picture of each option,** for a chat app that will not open a page. It needs a way to render a page on the machine, which no driver offers.
- **Checks on a mockup's result** (the notes filled, every path real), as the UX review's "Before you hand it over" list.
