# Build notes: <the feature's name>

<Once picked: "Selected: option <x>, <date>." Until then: "Options: <a, b>. Recommended: <x>.">

Made from <the spec or the review, by its path>. The pages beside this file are pictures of the design, not code to copy. Every path below was read on <date>; a row with no path is an open question, not a fact.

## Summary

<One paragraph: what the feature is, which kind of user it is for, the job it does for them, and the direction recommended or chosen, with one line of why.>

## Surface and the nearest screen

- **Surface:** <the app or the site; and the other one, if the feature is on both>
- **Nearest screen, which every option is built on:** <its path>: <one line on what it does and why it is the nearest>
- **Navigation and frame:** <where the feature sits in the product's navigation>

## Every screen that shows the same thing

Every screen, on every surface, that shows the thing this feature acts on. A thing often has several ways in. A screen left out here is how a feature ships half built.

| The thing, or a kind of it | Surface | Screen (path) | What changes there |
|---|---|---|---|

Any screen not changed is named under "Not in this feature", below.

## Components to reuse

| Element in the mockup | Component | Path |
|---|---|---|

## The design standard

The rules from `domain.rules` that the screen comes under, and the accessibility minimums.

| Rule | Pass, fail, or accepted exception | Note |
|---|---|---|

A fail stops the pick until it is fixed, or until the user accepts it by name.

## What changes, in the order it is built

| # | Path, or "new" | What changes | The nearest existing example |
|---|---|---|---|

## Data and contract

- **Stored data:** <new or changed, if any>
- **What passes between the server and the apps:** <new or changed, if any>
- **Every way the data is read** still carries what the feature writes: <the reads checked>

## Tests to write

One row for each kind of the thing in the screens table, and at least one path from end to end.

| Kind of test | What it proves |
|---|---|

## How it is switched on

<The switch that keeps it off for customers until it is signed off, and who sees it first.>

## What a release must carry

<Which surfaces must go out, and in what order: the server before the apps.>

## Not in this feature

<Screens and cases deliberately left out, each with one line of why.>

## Open questions

<Anything the input did not settle, or that needs a product decision. These are asked, never answered by the drawing.>
