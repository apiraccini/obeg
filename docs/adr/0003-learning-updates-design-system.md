# Learning updates the Design system; Corrections outrank Brand guidelines, then the website, then other documents

Adding a Brand source updates the Brand's existing Design system rather than rebuilding it from all sources. The Learning agent receives the current Design system plus the new sources and changes only what they establish. When sources disagree, a Correction wins over a Brand guideline, a Brand guideline wins over the website, and the website wins over any other uploaded document, such as a past email: the brand's own written rules are more deliberate than what a homepage happens to show, a single document shows one instance of the brand rather than its rules, and the user knows best of all.

Precedence is enforced twice. Within a Turn the agent follows it by instruction. Across Turns code refuses a write that would overwrite a field held by a higher-ranked source, and a Correction is never overwritten by a source. Every field records the exact place it came from (`ref`: sub-page URL, `guideline.pdf p.4`, or `you`), and code maps that ref to its source and kind.

## Considered Options

- **Rebuild from all sources on each change**: simpler to reason about, but it silently drops Corrections, and a non-deterministic model can make a good Design system worse.
- **Keep every version**: safe, but versioning is more than this project needs.
- **Precedence by instruction only**: cheap, but a Turn that rereads an old source could silently undo a Correction.

## Consequences

- A Correction is final: there is no undo back to the learned value.
- The brand guard remains: the agent calls `reject_source` when a source is about another brand; that source is marked failed and its entries are dropped, so a stray file cannot leak another brand's colours or address.
- A failed or stopped Turn rolls the Design system back to its state before the Turn.
