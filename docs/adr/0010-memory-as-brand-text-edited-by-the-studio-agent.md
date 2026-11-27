# Memory is one short text per Brand, edited by the Studio agent

The Learning loop keeps a Brand's lasting email preferences as one free-text Memory (cap 1500 characters, `memory.md` in the Brand folder), shared by all Users. The Studio agent edits it with `edit_memory(old, new)` (empty `old` appends, empty `new` deletes, `old` must occur exactly once, over the cap is a `ModelRetry` to prune), has the current Memory in its instructions every Turn, and says in its reply when it saved something. Precedence: this Turn's request, then Memory, then the Design system. Look facts (colours, fonts) are not Memory; they are Corrections. The user can also edit Memory directly in Studio.

## Considered Options

- **Structured preference list** (one record per rule): easy to edit, but rules are open-ended and the schema would force the model to categorise them.
- **Memory per User**: personal taste, but emails are a Brand's output and Users share Brands, so one User's taste would leak into the Brand's voice.
- **Memory inside the Design system**: one place, but it blurs what a source established with what use taught.
- **Store whole past Emails and retrieve**: heavier, and unreadable to the user.

## Consequences

- The cap forces the agent to merge and prune, so Memory stays something a user can read.
- Personal tastes are saved only when phrased as Brand rules; the agent pushes back otherwise.
- Memory the model learns can be wrong; the user sees it in the chat marker, the Studio popover and Setup, and can edit it.
