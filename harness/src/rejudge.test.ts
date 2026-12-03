import { expect, test } from "bun:test";
import type { Score } from "shared-types";
import { agreement } from "./rejudge";

const s = (scorer: string, g: number): Score => ({ scorer, value: (g - 1) / 4, passed: g >= 4, detail: null });
const all = (f: number, u: number, o: number) => [s("judge_faithfulness", f), s("judge_usefulness", u), s("judge_omissions", o)];

test("agreement counts matching verdicts and which judge is more lenient", () => {
  const first = new Map([["a", all(5, 4, 4)], ["b", all(4, 4, 2)], ["c", all(5, 5, 5)]]);
  const second = new Map([["a", all(5, 3, 4)], ["b", all(2, 4, 2)]]); // c was never re-graded
  const [faith, use, omit] = agreement(first, second);
  expect(faith).toEqual({ dimension: "judge_faithfulness", pairs: 2, pass_agreement: 0.5, exact_agreement: 0.5, mean_grade_diff: 1, only_first_passed: 1, only_second_passed: 0 });
  expect(use).toMatchObject({ pass_agreement: 0.5, mean_grade_diff: 0.5, only_first_passed: 1 });
  expect(omit).toMatchObject({ pass_agreement: 1, exact_agreement: 1, mean_grade_diff: 0 });
});
