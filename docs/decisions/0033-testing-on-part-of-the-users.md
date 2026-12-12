# 0033: Zuuba says when a change should be tested on part of the users

Decided by the owner 2026-11-30.

## Decision

1. **For every approved idea, and any change to how people sign up, pay or come back, the product manager decides whether a test on part of the users is worth it,** and writes the answer in the product spec with one line of why.
2. **It recommends a test only when all of these hold:** there is one number the change is meant to move; the change could make it worse; the answer would change what is done; there are enough users to tell within about a month; and the product can show two versions (`monitoring.experiments_with`).
3. **With too few users it says so,** and proposes switching the change on in steps and comparing before with after, named as the weaker thing it is.
4. **A test is the user's decision** (`approve test <n>`). A price, and any subject the user always wants to see, is never tested without the user's own word.
5. **The plan is written before the test starts,** and the data analyst reads the result once, at the end the plan set, with one of three answers: the new version did better, it did not, or it could not tell.
6. **Every test ends.** The losing version and its switch are removed as an order like any other.

## Why

- A founder with little experience either never tests, or tests everything and reads noise as an answer. Both cost more than they give. Most small products have too few users for most tests, and saying so is the useful advice.
- The decision belongs with the idea, so the product manager makes it. Reading numbers belongs with the hat that already knows how not to read too much into small ones, so the data analyst reads the result.
- A plan written after the result proves nothing, and a result read every day finds differences that are not there. Both rules are cheap to keep and expensive to learn.
- Zuuba never writes product code: workers build the switch and the measurement, from the spec.

## Left to later steps

- **A reader for the testing tool.** The first usage reader does not read a test's result yet.
- **How many users is enough** is left to the data analyst's judgement and its rule for small numbers. A worked sum belongs in the engine once a reader can feed it.
