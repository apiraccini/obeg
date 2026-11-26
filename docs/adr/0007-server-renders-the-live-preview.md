# The server renders the live preview, Section by Section

One Python renderer turns Sections into email HTML, for the live preview as well as for the HTML the user downloads. While a `write_section` call streams, the server renders the partial Section a few times a second and sends that Section's HTML over SSE; the browser swaps the matching node in the preview. What the user watches forming is exactly what gets sent.

## Considered Options

- **A TypeScript renderer for the preview**: no HTML on the wire and snappier updates, but two renderers drift, and the preview could differ from the sent Email.
- **Plain text while streaming, branded HTML when a Section completes**: simplest, but each Section jumps from plain text to its brand look.

## Consequences

- The renderer must accept a partial Section (missing fields render as empty space, never an error).
