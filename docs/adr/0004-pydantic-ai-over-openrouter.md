# Pydantic AI over OpenRouter for every model call

Every agent runs on Pydantic AI, and every model is reached through OpenRouter with one API key. The Design system, Sections and tool arguments are then all Pydantic models, so one set of types serves the agent, the API and storage. Pydantic AI streams typed events (including tool-call arguments as they are generated) without tying the code to one provider's API, and OpenRouter lets each step use the best model for the job by changing a model string.

## Considered Options

- **LangChain / LangGraph**: more concepts and indirection than this harness needs.
- **OpenAI Agents SDK**: ties the code to one provider.
- **A raw provider SDK**: the most transparent, but structured streaming, validation retries and the tool loop would be hand-built.
