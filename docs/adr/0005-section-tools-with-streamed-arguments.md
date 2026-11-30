# The email agent edits Sections through tools whose arguments stream to the UI

The email agent has three Email-editing tools, `write_section` (add, replace or move one Section), `remove_section` and `set_style` (the Email style: theme, fonts, button style, logo and footer wording), plus `view_email`, which shows the agent a screenshot of the Email as sent so it can check its own work, and `edit_memory` (ADR 0010). A first Email is a series of `write_section` calls; a follow-up such as "make it 30% and add urgency" is a few calls against the previous Revision, so nothing starts from a blank page. The Studio does not wait for a tool to run: the model's tool-call arguments are parsed as they stream and rendered as a partial Section, with the Section kind and then the Rationale before the content, so the user reads why a Section is changing while its content forms. The tool itself only validates and applies the finished Section.

## Considered Options

- **One structured output per turn holding the whole Section list**: simpler and streams with built-in partial validation, but every edit regenerates the whole Email and the user cannot watch a change land.
- **Tagged text parsed by our code** (e.g. `<section kind="hero">`): streams with any model, but loses typed validation and retries. Kept as the fallback if a model does not stream tool arguments.
- **One tool per operation or per Section kind**: more tools for the model to choose between, with no gain in streaming.

## Consequences

- The current Revision is also written after the user's message at the start of every turn (ADR 0008), so it never has to reconstruct the Email from earlier tool calls; a Revision is saved only when its turn completes.
- The chosen model must stream tool-call arguments in small chunks through OpenRouter; a throwaway spike confirmed this for `openai/gpt-6-luna` (chunks of about 4 characters) before the Studio was built, but on 2026-11-30 that model returned each tool call whole through OpenRouter, so the Studio uses `anthropic/claude-haiku-5.5`, at the same price, which streams small chunks.
- Argument order is requested through the schema and tool description but not guaranteed, even in strict mode, so the Studio reads partial arguments by field name, never by position.
