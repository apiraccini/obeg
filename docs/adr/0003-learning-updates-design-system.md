# Learning updates the Design system; Corrections outrank Brand guidelines, which outrank the website

Adding a Brand source updates the Brand's existing Design system rather than rebuilding it from all sources. The model receives the current Design system plus the new source and changes only what that source establishes. When sources disagree, a user Correction wins over a Brand guideline, and a Brand guideline wins over the website: the brand's own written rules are more deliberate than what a homepage happens to show, and the user knows best of all.

## Considered Options

- **Rebuild from all sources on each change**: simpler to reason about, but it silently drops Corrections, and a non-deterministic model can make a good Design system worse.
- **Keep every version**: safe, but versioning is more than this project needs.
