# 0007: Setup learns a project that is already running

Decided by the owner 2026-11-30.

## Decision

1. **Setup has two ways in.** On a new project it asks and recommends. On a project that is already running it learns first: it reads what is there and fills the profile with what it found.
2. **What it found is proposed, not assumed.** Each answer it could read is shown with where it was read from; each it could not is asked. The user confirms the profile before it is in force.
3. **Learning changes nothing.** It reads the repository, the code host, the checks and release scripts, and the services the project already uses. The only thing it writes is the proposed profile.
4. **It also says what is missing.** A running project is placed on the health ladder as it is found, so the first thing Zuuba proposes is the next rung, not a rebuild.
5. **The first project is the proof.** It is a live product; step 5 installs Zuuba on it this way.

## Why

- Most founders who find Zuuba will already have something running. An interview that asks what the repository could have answered wastes their time, and an answer typed from memory is more often wrong than one read from the code.
- Zuuba's rule is that everything about the user is a setup answer and nothing is assumed. Reading what exists and asking the user to confirm it keeps that rule; guessing would break it.
- Step 1 was this, done by hand: the first project's profile was filled by reading how it is run today, and came out with a short list of answers only the owner could give.

## Left to later steps

- **What setup can read, and from where,** for each section of the profile. Step 5, on the first project.
- **How the architect treats what is already chosen.** On a running project the cloud, the database and the services are facts to record. The architect recommends a change only when the user asks or the health ladder calls for one. Step 6.
