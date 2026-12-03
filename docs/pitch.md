# Pitch

## 30-second pitch: "what are you working on?"

> I built an eval harness for an AI agent that summarises clinical notes. Synthetic
> patients give me an answer key, and I plant traps in the notes: a drug the patient
> stopped, a dose that changed in the plan, an allergy buried in the social history.
> Every summary gets checked against the answer key and graded by an LLM judge, and a dbt
> pipeline fails the build if a new version regresses.
>
> The interesting part is what it caught. I gave the agent a drug-lookup tool to fix
> misspelled drug names. It did fix them, but on notes where the dose changed, the pass rate
> fell from 68% to 36%. The LLM judge passed most of those wrong doses. Only the deterministic
> checks caught them.

Close with a question: "How do you evaluate your agents today?"

## For the phone

Screenshots of the overview, compare and run-trace pages are in `docs/screenshots/`.
Keep them in a phone album to show the project without a laptop or a connection.
