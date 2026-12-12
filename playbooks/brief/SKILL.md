---
name: brief
description: Frames a rough, vague or large request in five lines (area, surface, what is wanted, what done looks like, what is out of scope) from the feature map's headings alone, then routes it to the playbook for that kind of order and starts the work. Use when a request does not yet name an area and a surface, or when the user says "brief this", "frame this first" or "tighten my prompt". Never a required first step.
---

# Brief: a rough ask, framed in five lines

The point is to **spend less effort finding the right code**, not to add a step. A brief costs one small read, and it must save more than that. A request that already names an area and a surface skips steps 1 to 3: go straight to step 4.

## Two ways to run this

- **Started by the user:** frame the request, show the five lines, and start the work in the same turn. The one question this playbook allows goes to the user.
- **Started by the manager with a brief of its own:** frame the request and stop after step 3. Send the five lines and the route to the manager as your `DONE`. The manager dispatches; you start nothing. The one question goes to the manager.

## 1. Find the area from the headings alone

- **If the project has a feature map** (`rulebooks.feature_map`), read its headings and nothing else. Pick the section the request touches from the names. Do not read the body of the map yet, and do not search the code yet.
- **If it has none,** use the top-level folders and the project's instructions (`rulebooks.project_instructions`) the same way: names only.
- **Settle words that mean two things.** If the project's instructions say what an ambiguous word means in this product, use that meaning and say which one you took.

## 2. Fill the five lines

| Line | Fill it from | Rule |
|---|---|---|
| **Area** | Step 1 | One section. Two only if the request really spans both. |
| **Surface** | The request's own words | Which part of the product (the server, the web app, the mobile app, a background job) and which kind of user. |
| **Goal** | The request | What the user sees or wants, in their words. Never a guessed cause. |
| **Done when** | The request, or else the obvious outcome | Something that can be checked: a screen state, an answer, a test. |
| **Out** | What the surface leaves out | At least the surfaces that were not named. Never widen what was asked for. |

- **A line you cannot fill is unknown, not guessed.**
- **Ask one question, and only when** the area or the surface is unknown and the two readings would send the work to different code.
- **Everything else:** take the sensible default and state it in the brief.

## 3. Show the brief

Print exactly this and nothing around it:

```
Area:      <the section>
Surface:   <part of the product> · <kind of user> · <screen or interface, if named>
Goal:      <the symptom or the want>
Done when: <an outcome that can be checked>
Out:       <what is left out>
Route:     <the playbook, or "here">
```

Do not ask for approval of the brief. Whoever gave the order interrupts if it is wrong.

## 4. Route it and start

Choose the kind of order from what the request is. The names in brackets are the ones the default profile uses; a project may have its own.

| The request is | Kind of order |
|---|---|
| A fault in production, with a user, a place or a screenshot | a production bug (prod_bug) |
| A new idea, or "should we build this" | an idea (idea) |
| A fix or a feature that can be described in a few sentences | a small change (small_change) |
| A written spec to build | a spec (spec) |
| "Why do people struggle with this", "make this screen simpler" | a complaint about how something works (ux_complaint) |
| "Test this", "sign this off" | a sign-off (sign_off) |
| A question, a lookup, an investigation that changes nothing | none: do it here |

- **The playbook** is the entry `routing.orders` has for that kind. Hand it the five lines as its input.
- **An order that fits no kind** and would change something is a question, not a guess.
- **Working here:** now read the feature map's section for the area, only that one, and start from the files it names.

## Rules

- **Never brief a brief.** Do not run this playbook on itself, and do not go back to framing in the middle of a task.
- **A brief is not a plan.** No list of files, no steps, no design. Those belong to the playbook the order is routed to.
- **A brief names areas, not code.** Any file, function or stored-data name still has to be read before it is written down.

## What comes back

The five lines and the route. In the user's own session the routed work then starts at once and its playbook says what it returns. Under the manager, the five lines and the route are the whole `DONE`: what was framed, nothing to follow up, and the route as the recommendation.
