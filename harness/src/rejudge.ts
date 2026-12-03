// Re-judge: grade summaries already in a suite's trace file with another judge model, then
// measure how far the two judges agree. The trace files are never touched; the second
// judge's grades go to data/rejudge/<suite_run_id>__<model>.jsonl, one line per run.
//   bun run rejudge --suite <id> --judge ollama-cloud/gpt-oss:120b [--concurrency 4]
// Rerunning with the same arguments skips runs already graded, so a killed run resumes.
import { appendFileSync, existsSync, mkdirSync, readFileSync } from "node:fs";
import { parseArgs } from "node:util";
import { modelClient, type ModelClient } from "agent";
import type { Score, TraceEvent } from "shared-types";
import type { GroundTruth } from "./ground-truth";
import { JUDGE_PROMPT_VERSION, judge } from "./judge";
import { readEvents, type Case } from "./suite";

export const REJUDGE_DIR = `${import.meta.dir}/../../data/rejudge`;

export type Rejudgement = {
  run_id: string;
  suite_run_id: string;
  test_case_id: string;
  agent_version: string;
  judge_model: string;
  judge_prompt_version: string;
  scores: Score[]; // empty when the judge failed
  input_tokens: number | null;
  output_tokens: number | null;
  latency_ms: number;
  error: string | null;
};

const DIMENSIONS = ["judge_faithfulness", "judge_usefulness", "judge_omissions"] as const;
const grade = (s: Score) => Math.round(s.value * 4 + 1); // values are (grade - 1) / 4

export type Agreement = {
  dimension: string;
  pairs: number;
  pass_agreement: number; // share of runs both judges passed or both failed
  exact_agreement: number; // share with the same 1-5 grade
  mean_grade_diff: number; // first judge minus second: above 0, the first is more lenient
  only_first_passed: number; // runs the first judge passed and the second failed
  only_second_passed: number;
};

/** Agreement per judge dimension between two sets of judge scores for the same runs, keyed by run_id. */
export function agreement(first: Map<string, Score[]>, second: Map<string, Score[]>): Agreement[] {
  return DIMENSIONS.map((dimension) => {
    const pairs: [Score, Score][] = [];
    for (const [runId, scores] of first) {
      const a = scores.find((s) => s.scorer === dimension);
      const b = second.get(runId)?.find((s) => s.scorer === dimension);
      if (a && b) pairs.push([a, b]);
    }
    const n = pairs.length || 1;
    return {
      dimension,
      pairs: pairs.length,
      pass_agreement: pairs.filter(([a, b]) => a.passed === b.passed).length / n,
      exact_agreement: pairs.filter(([a, b]) => grade(a) === grade(b)).length / n,
      mean_grade_diff: pairs.reduce((sum, [a, b]) => sum + grade(a) - grade(b), 0) / n,
      only_first_passed: pairs.filter(([a, b]) => a.passed && !b.passed).length,
      only_second_passed: pairs.filter(([a, b]) => !a.passed && b.passed).length,
    };
  });
}

export function readRejudgements(file: string): Rejudgement[] {
  if (!existsSync(file)) return [];
  return readFileSync(file, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l));
}

/** A client that adds up the tokens of every call made through it. */
function counting(client: ModelClient) {
  const usage = { input_tokens: 0 as number | null, output_tokens: 0 as number | null };
  const wrapped: ModelClient = {
    spec: client.spec,
    async chat(messages, options) {
      const reply = await client.chat(messages, options);
      usage.input_tokens = reply.input_tokens === null || usage.input_tokens === null ? null : usage.input_tokens + reply.input_tokens;
      usage.output_tokens = reply.output_tokens === null || usage.output_tokens === null ? null : usage.output_tokens + reply.output_tokens;
      return reply;
    },
  };
  return { wrapped, usage };
}

/** Grades every judged run in `events` not yet in `file` with `client`, `concurrency` at a time. */
export async function rejudge(opts: { events: TraceEvent[]; cases: Map<string, Case>; client: ModelClient; file: string; concurrency: number; log?: (l: string) => void }) {
  const { events, cases, client, file, concurrency, log = console.log } = opts;
  const done = new Set(readRejudgements(file).map((r) => r.run_id));
  const todo = events.filter((e) => e.parsed_output && e.scores.some((s) => s.scorer.startsWith("judge_")) && !done.has(e.run_id));
  log(`${todo.length} to grade, ${done.size} already graded`);
  let next = 0;
  let finished = 0;
  const worker = async () => {
    while (next < todo.length) {
      const e = todo[next++]!;
      const c = cases.get(e.test_case_id);
      if (!c) throw new Error(`test case ${e.test_case_id} not in the dataset`);
      const { wrapped, usage } = counting(client);
      const started = performance.now();
      let scores: Score[] = [];
      let error: string | null = null;
      try {
        scores = await judge(c.note, c.ground_truth as GroundTruth, e.parsed_output!, wrapped);
      } catch (err) {
        error = err instanceof Error ? err.message : String(err);
      }
      const row: Rejudgement = {
        run_id: e.run_id, suite_run_id: e.suite_run_id, test_case_id: e.test_case_id, agent_version: e.agent_version,
        judge_model: client.spec, judge_prompt_version: JUDGE_PROMPT_VERSION, scores, ...usage,
        latency_ms: Math.round(performance.now() - started), error,
      };
      appendFileSync(file, JSON.stringify(row) + "\n");
      log(`[${++finished}/${todo.length}] ${e.test_case_id} ${error ? `ERROR ${error}` : scores.map((s) => grade(s)).join("/")}`);
    }
  };
  await Promise.all(Array.from({ length: Math.min(concurrency, todo.length) }, worker));
}

export function formatAgreement(rows: Agreement[], first: string, second: string): string {
  const pct = (x: number) => `${Math.round(x * 100)}%`.padStart(5);
  const lines = [`${first} vs ${second}`, "dimension            pairs  pass-agree  exact  mean diff  only 1st passed  only 2nd passed"];
  for (const r of rows) {
    lines.push(`${r.dimension.padEnd(20)} ${String(r.pairs).padStart(5)}  ${pct(r.pass_agreement).padStart(10)}  ${pct(r.exact_agreement)}  ${r.mean_grade_diff.toFixed(2).padStart(9)}  ${String(r.only_first_passed).padStart(15)}  ${String(r.only_second_passed).padStart(15)}`);
  }
  return lines.join("\n");
}

if (import.meta.main) {
  const { values } = parseArgs({
    options: {
      suite: { type: "string", multiple: true },
      judge: { type: "string" },
      concurrency: { type: "string", default: "4" },
    },
  });
  if (!values.suite?.length || !values.judge) {
    console.error("usage: bun run rejudge --suite <suite_run_id> [--suite <id> ...] --judge <provider>/<model>");
    process.exit(1);
  }
  mkdirSync(REJUDGE_DIR, { recursive: true });
  const client = modelClient(values.judge);
  for (const suite of values.suite) {
    const events = readEvents(suite);
    if (!events.length) throw new Error(`no trace events for suite ${suite}`);
    const dataset = events[0]!.dataset_version;
    const all: Case[] = readFileSync(`${import.meta.dir}/../../datasets/notes_${dataset}.jsonl`, "utf8").trim().split("\n").map((l) => JSON.parse(l));
    const file = `${REJUDGE_DIR}/${suite}__${values.judge.replaceAll("/", "_")}.jsonl`;
    await rejudge({ events, cases: new Map(all.map((c) => [c.case_id, c])), client, file, concurrency: Number(values.concurrency) });

    const original = new Map(events.map((e) => [e.run_id, e.scores]));
    const rows = readRejudgements(file);
    const regraded = new Map(rows.filter((r) => !r.error).map((r) => [r.run_id, r.scores]));
    console.log(`\n${formatAgreement(agreement(original, regraded), events[0]!.judge_model ?? "original", values.judge)}`);
    const tokens = (k: "input_tokens" | "output_tokens") => rows.reduce((s, r) => s + (r[k] ?? 0), 0);
    console.log(`errors: ${rows.filter((r) => r.error).length}; tokens: ${tokens("input_tokens")} in, ${tokens("output_tokens")} out\n${file}\n`);
  }
}
