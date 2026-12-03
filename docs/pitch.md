# Pitch and demo script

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

## Two-minute demo (screen recording)

Run `make dev` and open http://localhost:3000.

| Time | Screen | Say |
|---|---|---|
| 0:00 | Overview | "This is the eval dashboard for a clinical-note summariser. Each row is an agent version run over 100 synthetic notes with planted traps." |
| 0:15 | Overview tiles and category chart | "Pass rate, allergy recall, anything made up, latency. By category you can see which trap each version struggles with." |
| 0:35 | Compare, agent 1 vs agent 2 on dataset v1 | "Version 2 added a medication lookup tool. Overall it looks like noise, but dose_change fell 31 points, and the build's regression gate failed on it." |
| 0:55 | Click a newly failing dose_change case, then "after" | "Here's one run. The note's plan cuts the dose to one tablet. The summary kept two, copied from the med list it had just looked up." |
| 1:15 | Judge panel on the same trace | "The LLM judge gave it a pass on faithfulness. I re-graded every summary with a second judge: kimi passed 9 of 11 of these wrong summaries, gpt-oss:120b passed 4. Judges are lenient exactly where it matters." |
| 1:35 | Compare, agent 1 on v1 vs agent 1 on v2 | "Then I had an LLM rewrite every note to read like a real clinician wrote it, with a guard that rejects any rewrite that loses a fact or a trap. Here's the same agent on the realistic notes." |
| 1:50 | Back to Overview | "Python for the data, TypeScript for the agent, one trace contract between them. It's on GitHub." |

## For the phone

Screenshots of the overview, compare and run-trace pages are in `docs/screenshots/`.
Keep them in a phone album, so the demo works without a laptop or a connection.
