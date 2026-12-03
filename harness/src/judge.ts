// LLM-as-judge: grades what string matching cannot, such as whether the narrative is faithful
// and useful, and whether anything clinically important was left out (conditions included,
// where "HTN" vs "Essential hypertension" defeats the deterministic scorers).
import { readFileSync } from "node:fs";
import { z } from "zod";
import { shortHash, type ModelClient } from "agent";
import type { Score, Summary } from "shared-types";
import type { GroundTruth } from "./ground-truth";
import { scorable } from "./scorers";

export const JUDGE_PROMPT = readFileSync(`${import.meta.dir}/../prompts/judge.md`, "utf8").trimEnd();

const Grade = z.strictObject({ score: z.int().min(1).max(5), rationale: z.string() });
export const Verdict = z.strictObject({ faithfulness: Grade, usefulness: Grade, omissions: Grade });
export type Verdict = z.infer<typeof Verdict>;

// Derived from the prompt and the verdict schema, both of which the judge sees; it is written
// into every trace event, so a judge change can be told apart from an agent change.
export const JUDGE_PROMPT_VERSION = shortHash(JUDGE_PROMPT + JSON.stringify(z.toJSONSchema(Verdict)));

export const PASS_MARK = 4; // a grade of 4 or 5 passes

const MAX_ATTEMPTS = 2;

// ponytail: reasoning off. kimi-k2.6 thinks for over a minute on this prompt, and Ollama Cloud
// drops a non-streamed request at 60 s (checked 2026-10-30); off, it answers in about 12 s.
// Stream the reply if a reasoning judge is ever wanted.

/** Three judge scores (judge_faithfulness, judge_usefulness, judge_omissions), value scaled to 0-1. Throws if the judge fails twice. */
export async function judge(note: string, truth: GroundTruth, summary: Summary, client: ModelClient): Promise<Score[]> {
  const record = {
    medications: truth.medications.map((m) => m.name),
    allergies: scorable(truth).map((a) => a.substance), // without "Allergic disposition", which names no substance
    conditions: truth.conditions.map((c) => c.name),
  };
  const content = `NOTE:\n${note}\n\nRECORD:\n${JSON.stringify(record, null, 2)}\n\nSUMMARY:\n${JSON.stringify(summary, null, 2)}`;
  let problem = "";
  for (let attempt = 1; attempt <= MAX_ATTEMPTS; attempt++) {
    const reply = await client.chat([{ role: "system", content: JUDGE_PROMPT }, { role: "user", content }], { schema: Verdict, reasoning_effort: "none" });
    try {
      const text = reply.text;
      const verdict = Verdict.parse(JSON.parse(text.slice(text.indexOf("{"), text.lastIndexOf("}") + 1)));
      return (["faithfulness", "usefulness", "omissions"] as const).map((k) => ({
        scorer: `judge_${k}`,
        value: (verdict[k].score - 1) / 4,
        passed: verdict[k].score >= PASS_MARK,
        detail: `${verdict[k].score}/5: ${verdict[k].rationale}`,
      }));
    } catch (e) {
      problem = e instanceof Error ? e.message : String(e);
    }
  }
  throw new Error(`judge reply unusable after ${MAX_ATTEMPTS} attempts: ${problem}`);
}
