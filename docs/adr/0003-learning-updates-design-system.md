# Learning updates the Design system; Corrections outrank Brand guidelines, then the website, then other documents

Adding a Brand source updates the Brand's existing Design system rather than rebuilding it from all sources. The model receives the current Design system plus the new source and changes only what that source establishes. When sources disagree, a user Correction wins over a Brand guideline, a Brand guideline wins over the website, and the website wins over any other uploaded document, such as a past email: the brand's own written rules are more deliberate than what a homepage happens to show, a single document shows one instance of the brand rather than its rules, and the user knows best of all.

## Considered Options

- **Rebuild from all sources on each change**: simpler to reason about, but it silently drops Corrections, and a non-deterministic model can make a good Design system worse.
- **Keep every version**: safe, but versioning is more than this project needs.

## Consequences

- Every extraction names the brand its source is from; a source about another brand fails and changes nothing, so a stray file cannot leak another brand's colours or address.
