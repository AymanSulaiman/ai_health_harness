"""The whole pipeline behind one command. Run it from the repository root.

uv run --project data_processing ai-health-harness               every step, in order
uv run --project data_processing ai-health-harness generate      generate seeded Synthea patients into DuckDB
uv run --project data_processing ai-health-harness ground-truth  build data/ground_truth.jsonl from the patients
uv run --project data_processing ai-health-harness notes         render test-case notes into datasets/notes_<version>.jsonl
uv run --project data_processing ai-health-harness med-reference write data/med_reference.json for the agent's drug lookup
uv run --project data_processing ai-health-harness realism       rewrite the notes with an LLM into datasets/notes_v2.jsonl

`realism` calls a model, so running every step leaves it out; run it by name.
"""

import sys
import time


def run_generate() -> None:
    from ai_health_harness import synthea

    synthea.run()


def run_ground_truth() -> None:
    from ai_health_harness import ground_truth

    ground_truth.run()


def run_notes() -> None:
    from ai_health_harness import notes

    notes.run()


def run_med_reference() -> None:
    from ai_health_harness import med_reference

    med_reference.run()


def run_realism() -> None:
    from ai_health_harness import realism

    realism.run()


STEPS = {"generate": run_generate, "ground-truth": run_ground_truth, "notes": run_notes, "med-reference": run_med_reference}
ON_DEMAND = {"realism": run_realism}  # run only by name


def main() -> None:
    args = sys.argv[1:]
    steps = {**STEPS, **ON_DEMAND}
    if len(args) > 1 or (args and args[0] not in steps):
        sys.exit(__doc__)
    for name in args or STEPS:
        started = time.monotonic()
        print(f"== {name}", flush=True)
        steps[name]()  # an exception stops the pipeline with a non-zero exit
        print(f"== {name} done in {time.monotonic() - started:.0f}s", flush=True)
