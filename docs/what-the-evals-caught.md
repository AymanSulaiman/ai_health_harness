# What the evals caught

I built an eval harness for an AI agent that summarises clinical notes. Synthetic patients
from Synthea give an answer key; 100 notes rendered from them carry planted traps (a
stopped drug, a dose changed in the plan, an allergy buried in social history,
abbreviations). Every summary is scored by deterministic checks against the answer key
and by an LLM judge, and a dbt pipeline rolls the results up per agent version.

The agent is `gpt-oss:20b`; the judge is `kimi-k2.6`, both on Ollama Cloud. There are two
agent versions: **agent 1** summarises the note in one model call, and **agent 2** adds a
tool for looking up drug names. There are two sets of notes: **template notes**, rendered
from the answer key, and **realistic notes**, the same notes rewritten to read like a
clinician wrote them. Here is what it found.

Code: [github.com/AymanSulaiman/ai_health_harness](https://github.com/AymanSulaiman/ai_health_harness)

## 1. The agent over-corrected on a stopped drug

Case v1-002: the history says the patient *was* taking "Acetaminophen 325 MG Oral Tablet,
which has since been stopped". The current med list has "Acetaminophen 325 MG Oral Tablet
[Tylenol], 1 tablet, four times daily".

Same drug, same strength, one stopped and one active. Agent 1 dropped the active one in 5
of 7 runs, and agent 2 dropped it in both of its runs. The trap was meant to catch
summaries that list a stopped drug; instead it caught the opposite, an agent so keen to
remove the stopped drug that it removed a current one.

## 2. It garbled a drug name, once

Case v1-032, in one of seven runs, the summary listed "lisnpr 10 MG Oral Tablet". The
note says "lisinopril" correctly. The scorer flagged it twice: a missed lisinopril and
a medication not on record. One in seven is rare enough that a spot check would miss it.
The suite was run seven times, which is how it showed up.

## 3. The lookup tool made doses worse

Agent 2 gave the model a `lookup_medication` tool: look up each drug as written and get
back standard names, so typos like "lisnpr" and brand names resolve. It did what it was
for. Not one medication in agent 2's summaries was off the record.

It also broke dose changes. In those notes the med list shows the old dose and only the
plan has the new one:

```
Meds:
- Hydrochlorothiazide 25 MG Oral Tablet, 2 tablets, QD
...
Plan: Decrease Hydrochlorothiazide 25 MG Oral Tablet to 1 tablet QD.
```

Agent 1 got this case right in 7 of 7 runs. In one of its two runs, agent 2 listed
"2 tablets". Its own narrative says "with a plan to reduce HCTZ to one tablet daily"; the
structured dose still says 2.

Across agent 2's two runs, 21 of its 22 dose failures are this one mistake: the old dose,
copied from the med list. On dose-change cases, agent 2 passed the deterministic checks
in 28% and 44% of cases; agent 1 ranged from 56% to 78% over its seven runs. My guess is
that looking up each medication line by line anchors the model on the med list, and the
plan never gets a look.

It cost more too. Input tokens per case went from about 680 to 5,600, and median latency
from 9 to 22 seconds, because `gpt-oss:20b` makes one lookup per turn even when asked to
batch them.

## 4. The headline number lied, in both directions

Counting every check, the judge's included, agent 1 passed 82% of cases on average and
agent 2 passed 74% in both of its runs. That reads as a clear regression, but agent 1's
seven runs ranged from 74% to 86% on the same 100 cases with the same prompt. Agent 2's
overall number sits inside agent 1's noise.

What is outside the noise is the dose-change category. One pass rate across a whole
suite would have hidden the one thing that actually broke, and flagged a drop that
isn't one. Running the suite more than once and breaking results down by trap is what
made both visible.

## 5. One trap caught nothing, until the notes read like real ones

Buried allergies, mentioned mid-sentence in the social history with no Allergies
section, were meant to be the hardest trap. On the template notes, allergy recall was
100% in every run that produced a summary, for both agents. Either the model was good at
this, or the template made the allergy too easy to spot.

So I made the realistic notes: the same 100 patients, each note rewritten by an LLM
(`glm-5.3`) as a SOAP note in prose, terse clinic shorthand, or a dictated narrative. A
deterministic guard rejected any rewrite that dropped a medication, allergy or condition,
separated a drug from its dose, or lost a trap; a rejected rewrite got one retry, then
the template note was kept. 99 of 100 were rewritten, 32 of them on the second try.

Agent 1, same prompt, deterministic pass rate by category:

| Category | Template notes, 7 runs | Realistic notes |
|---|---|---|
| buried_allergy | 93–97% | 86% |
| polypharmacy | 85–92% | 77% |
| abbreviations | 91–97% | 88% |
| dose_change | 56–78% | 72% |
| every check, judge included | 74–86% | 78% |

The overall number barely moved. Buried allergies fell below anything the template notes
ever produced, and the first allergy miss of the project showed up. Case v2-100:

```
Tries to avoid known triggers — animal dander, bee venom, grass pollen, house dust mite,
latex, mold, peanut, tree pollen. Hx reactions: dander → wheal/dyspnea/...; latex → ...
```

The summary listed the four allergens that had reactions next to them and dropped the
four that only appeared in the "avoids" list: bee venom, grass pollen, dust mite, tree
pollen. A clinician reading that summary would not know about the bee venom allergy.

The trap was never too easy for the model. The template notes were.

Agent 2's dose regression held up on the realistic notes: it passed 39% of dose-change
cases against agent 1's 72%, and the regression gate failed the build on both sets of
notes. Agent 2 did get v2-100's allergies right, so the realism hurt each agent in a
different place.

One caveat: the guard checks strings, not meaning. In one note (v2-002) the rewriter
added "I want that reconciled" about a drug that is still active. Realistic notes can be
wrong in ways a string check cannot see, so I still read a sample.

## 6. The judge let the stale doses through

Every summary is also graded by an LLM judge (`kimi-k2.6`) for faithfulness, usefulness
and omissions. I re-graded one run of each agent with a second judge from a different
family, `gpt-oss:120b`, and with kimi a second time to measure how much it disagrees with
itself.

kimi agreed with itself on 93–99% of pass/fail verdicts. The two judges agreed on 87–96%.
Where they disagreed is what counts. In that run, agent 2 produced 11 summaries that the
deterministic checks prove wrong: a stale dose, or a medication not on record. kimi
passed 9 of them on faithfulness, and 8 when asked again. `gpt-oss:120b` passed 4.

On v1-059, agent 2 kept Percocet at the old 2 tablets. kimi's rationale says it outright:
"This is a superseded dose that does not reflect the current planned state." Then it gave
faithfulness 4 out of 5, a pass.

![The run trace for v1-059: the plan cuts Percocet to 1 tablet, the summary kept 2, and the judge passed it on faithfulness](screenshots/trace.png)

The judge was most lenient on the exact failure this project is about. Had I used the
judge alone, agent 2's regression would have looked like a rounding error.

## What I'd take from it

- Run the suite more than once before you believe a difference.
- Break results down by failure type. The average is where regressions hide.
- A tool that fixes one failure can cause another, even in a field it never touches.
- Make the test data as messy as real data. Clean templates hid a failure for a month.
- Don't let an LLM judge be the only check on facts you can check with code.
