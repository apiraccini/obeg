# Evaluation plan

Design of the evaluation of the two agents; the README has a short summary. Evals call real models, cost money and run slowly, so they are separate from `just test`, which stubs the model and proves the harness.

## Approach
- Two suites, one per agent, so each fails for one reason only. A core subset runs on every prompt or agent change; the full set runs before a model swap.
- Core hard cases: a thin website, a non-English Brand (Lavazza, Italian), a dark theme on request on a light Brand and a prompt against the Brand.
- Each case runs 3 times and reports mean, minimum and spread, never one score. Deterministic checks fail a trial; reliability-critical ones (hallucination, refusal of another brand's source) need all trials to pass.
- Judge: a top-tier model from another provider than the agent's, pinned to a version, one call per metric, seeing the gold Design system, the request and the output (for Studio the Email text and a screenshot).
- Human: a spot-read of 5 core Emails per release, besides gold labelling and calibration.
- A model swap reports quality, cost and time next to the current model.

## Learning suite
Goal: the Design system matches the sources, and on a weak source a field stays empty instead of invented.

- Test set: at least 10 sources, two or more per tier. Core: one per tier (4).
  - Rich: website and Brand guideline.
  - Normal: website only.
  - Thin: little usable text; gaps stay empty.
  - Adversarial: non-English site, conflicting sources, a document of another brand.
- Gold: one hand-labelled Design system per source, in the app's schema. Each field has an expected value and a tolerance (for example a hex distance), or is "must be empty". A failed fetch is an infrastructure error, reported apart from the score.
- Deterministic: field match against gold (theme, colours, font, logo); provenance (every cited page was read, example phrases appear verbatim); precedence outcomes and refusal of another brand's source; hallucination rate (values where gold says "empty") and coverage.
- Judge: voice fidelity.

## Studio suite
Goal: the Email is faithful to the Design system and to the request.

- Test set: a case is a Design system tier (the Learning tiers, from the gold files) and a prompt tier. The matrix is 4 by 6, 24 cases.
  - Simple: a short request for a new Email.
  - Detailed: several constraints, with facts missing (dates, codes).
  - Follow-up: an edit of the current Email, one or two Turns.
  - Conflict: a request against the Brand (other colour, other tone).
  - Memory: a preference given once, checked on the next Email.
  - Theme: the other theme (dark on a light Brand).
- Core: 10 cases, the Rich row (6) plus Adversarial with Theme, Thin with Simple, Thin with Detailed and Adversarial with Follow-up.
- Gold: no gold Email, since many are valid. The gold Design system and the prompt are the specification; a follow-up is compared with the previous Revision.
- Deterministic: the Email renders (a screenshot of the HTML is not blank); colours and fonts come from the Design system unless flagged off-brand; placeholders instead of invented dates, codes and prices; subject and preheader within length; language matches; after a follow-up the untouched Sections are unchanged; a saved preference shows in the next Email.
- Judge: prompt fit, brand voice, copy quality and Rationale truth.

## Judge metrics
What the judge evaluates, because code cannot check it. The exact questions, scale and pass threshold are decided when the suites are built, and fixed by calibration.
- Voice fidelity (Learning): tone, formality, person and do's and don'ts match the gold, and nothing is claimed that the source does not show.
- Prompt fit (Studio): everything asked is there, what is ruled out is absent, a Conflict departure is made and flagged, a Memory preference is applied.
- Brand voice (Studio): the copy matches the gold voice and avoids the words the Brand avoids.
- Copy quality (Studio): a clear subject line, one clear call to action, no filler.
- Rationale truth (Studio): each Rationale describes its Section as it is, without false claims.

## Trust
- Calibration: about 30 outputs labelled pass or fail by hand; the judge must agree on at least 80%, otherwise its questions are rewritten. Repeated when the judge model or the questions change.
- Sanity checks: the gold Design system as output scores perfectly; an empty output fails.
- Gold files get a second review. Failures and large score changes are read as transcripts before the number is believed.

## Cost
Estimate with fixed assumptions:
- Agent cost per trial: about $0.007 for a Learning source and $0.0035 for a Studio case, from the README figures.
- Judge: $3 / $15 per million input / output tokens, about 4k input (gold Design system, request, Email text and a screenshot) and 300 output tokens per call, so about $0.017 per call.
- 3 trials per case; Learning has 1 judge call per trial, Studio has 4.

| Part | Trials | Agent | Judge calls | Judge | Total |
|---|---|---|---|---|---|
| Full: Learning, 10 sources | 30 | $0.20 | 30 | $0.50 | $0.70 |
| Full: Studio, 24 cases | 72 | $0.25 | 288 | $4.90 | $5.15 |
| Core: Learning, 4 sources | 12 | $0.08 | 12 | $0.20 | $0.28 |
| Core: Studio, 10 cases | 30 | $0.10 | 120 | $2.05 | $2.15 |

A full run costs about $6 and the core subset about $2.5, over 90% of it the judge. The cost log keeps the real figures, so measurements replace the estimate after the first run.
