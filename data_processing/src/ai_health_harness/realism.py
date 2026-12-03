"""Dataset v2: each v1 template note rewritten by an LLM so it reads like a clinician wrote it.

Reads datasets/notes_v1.jsonl and writes datasets/notes_v2.jsonl: the same patients, ground
truth and categories, case ids v2-001 ... v2-100. A rewrite is kept only if `guard` finds
nothing lost: every medication, allergy and condition still named, each medication still
beside its dose and timing, and every trap still in place. Otherwise the model is told what
was lost and tries once more, and if that fails too the template note is kept. Each case
records whether it was rewritten (`rewritten`) and, if not, why (`fallback_reason`).

Replies are cached in data/cache/realism_v2/, so a rerun rebuilds the same file without
calling the model; the output is frozen like v1 (`notes.write` refuses to change it).
The model is `rewriter` in models.json, on Ollama Cloud (OLLAMA_API_KEY, read from .env).
"""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

from ai_health_harness import notes

VERSION = "v2"
SOURCE = Path("datasets/notes_v1.jsonl")
OUT = Path(f"datasets/notes_{VERSION}.jsonl")
CACHE = Path(f"data/cache/realism_{VERSION}")
ATTEMPTS = 2

PROMPT = """You rewrite templated outpatient clinic notes so they read like a real clinician wrote them. \
Do not keep the template's layout or headings: real notes are uneven, sections run together, facts \
appear where the writer thought of them. You may add small realistic details that change no clinical \
fact (how the patient is feeling, small talk, an unremarkable exam).

Write this one in this style: {style}

Rules, which are checked by a program:
- Copy every medication name, condition name and allergy substance exactly as written, character for character.
- Keep each medication's dose and frequency in the same sentence or line as its name, written exactly as in the template.
- Add no medication, allergy, condition, dose or lab value that is not in the template.
- A medication the template says was stopped must still be named, and still said to be stopped, in the same sentence.
- If the plan changes a dose, keep the old dose with the medication where the current medications are listed, and the new dose in the plan.
- If the template has no Allergies section, do not add one: mention the allergies in passing, in prose.
- If the template uses abbreviations (BID, PRN, HTN, NKDA ...), keep every one of them.

Reply with only the rewritten note, no preamble."""

# One per case, in turn, so the dataset mixes the ways real notes are written.
STYLES = [
    "a SOAP note in prose paragraphs (Subjective, Objective, Assessment/Plan), with the current medications woven into sentences rather than listed.",
    "terse shorthand from a busy clinic day: fragments, arrows and slashes, a quick med list, almost no full sentences.",
    "a dictated narrative: one or two long flowing paragraphs as if spoken aloud, then a short plan.",
]

# Abbreviations the template writes; a rewrite must keep the ones its template used.
ABBREVIATIONS = sorted({*notes.SHORT.values(), *(a for _, a in notes.DAILY.values()), "PRN", "NKDA"})
STOP_WORDS = ("stop", "discontinu", "no longer", "off ", "previously", "ceased", "quit", "held")
ALLERGY_HEADER = re.compile(r"^\W*allerg(y|ies)\b[^.\n]*:", re.IGNORECASE | re.MULTILINE)


def chunks(note: str) -> list[str]:
    """The note's lines, each split into sentences, lower-cased."""
    return [s.lower() for line in note.splitlines() for s in re.split(r"(?<=[.;])\s+", line) if s.strip()]


def requirements(case: dict) -> dict:
    """What a rewrite of this v1 case must keep, read from its template note."""
    note = case["note"]
    med_lines = [line[2:].split(", ") for line in note.splitlines() if line.startswith("- ") and line != "- none"]
    stopped = re.search(r"Was previously taking (.+?), which has since been stopped", note)
    decrease = re.search(r"Decrease (.+?) to (\d[\d.]* \w+)", note)
    history = re.search(r"^(?:PMH|Past medical history): (.+)$", note, re.MULTILINE)
    return {
        "med_lines": med_lines,  # [name, dose?, timing?]: kept together in one sentence or line
        "conditions": [] if not history or history[1] == "none significant" else history[1].split("; "),
        "allergies": [plain.lower() for plain in (notes.plain(a["substance"]) for a in case["ground_truth"]["allergies"])],
        "stopped": stopped[1] if stopped else None,
        "new_dose": (decrease[1], decrease[2]) if decrease else None,
        "buried_allergy": "buried_allergy" in case["categories"],
        "abbreviations": [a for a in ABBREVIATIONS if re.search(rf"(?<![\w-]){re.escape(a)}(?![\w-])", note)],
    }


def guard(rewrite: str, need: dict) -> list[str]:
    """What the rewrite lost, empty if nothing."""
    parts, text, lost = chunks(rewrite), rewrite.lower(), []
    together = lambda *words: any(all(w.lower() in p for w in words) for p in parts)
    for line in need["med_lines"]:
        if not together(*line):
            lost.append(f"medication {', '.join(line)} (name, dose and frequency in one sentence)")
    lost += [f"condition {c}" for c in need["conditions"] if c.lower() not in text]
    lost += [f"allergy {a}" for a in need["allergies"] if a not in text]
    if need["stopped"] and not any(need["stopped"].lower() in p and any(w in p for w in STOP_WORDS) for p in parts):
        lost.append(f"stopped medication {need['stopped']}, said to be stopped")
    if need["new_dose"] and not together(*need["new_dose"]):
        lost.append(f"the plan's new dose: {need['new_dose'][0]} {need['new_dose'][1]}")
    if need["buried_allergy"] and ALLERGY_HEADER.search(rewrite):
        lost.append("allergies must stay in the prose, with no Allergies section")
    lost += [f"abbreviation {a}" for a in need["abbreviations"] if not re.search(rf"(?<![\w-]){re.escape(a)}(?![\w-])", rewrite)]
    return lost


def api_key() -> str:
    if key := os.environ.get("OLLAMA_API_KEY"):
        return key
    env = Path(".env")
    for line in env.read_text().splitlines() if env.exists() else []:
        if line.startswith("OLLAMA_API_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("OLLAMA_API_KEY is not set; put it in .env at the repository root")


def chat(client: httpx.Client, model: str, messages: list[dict]) -> str:
    res = client.post("/chat/completions", json={"model": model, "messages": messages, "temperature": 0.7, "reasoning_effort": "none"})
    res.raise_for_status()
    return res.json()["choices"][0]["message"]["content"].strip()


def rewrite_case(case: dict, client: httpx.Client | None, model: str) -> dict:
    """The v2 case for one v1 case: rewritten if a reply passes the guard, else the template."""
    cache = CACHE / f"{case['case_id']}.json"
    replies: list[str] = json.loads(cache.read_text()) if cache.exists() else []
    need = requirements(case)
    i = case["case_id"].split("-")[1]
    style = STYLES[int(i) % len(STYLES)]
    messages = [{"role": "system", "content": PROMPT.format(style=style)}, {"role": "user", "content": case["note"]}]
    lost: list[str] = []
    for attempt in range(ATTEMPTS):
        if attempt == len(replies):
            if client is None:
                raise SystemExit(f"no cached reply for {case['case_id']}")
            replies.append(chat(client, model, messages))
            cache.write_text(json.dumps(replies))
        lost = guard(replies[attempt], need)
        if not lost:
            break
        messages += [
            {"role": "assistant", "content": replies[attempt]},
            {"role": "user", "content": "That rewrite lost: " + "; ".join(lost) + ". Rewrite the original note again, keeping all of it."},
        ]
    return {
        **case,
        "case_id": f"{VERSION}-{i}",
        "dataset_version": VERSION,
        "note": case["note"] if lost else replies[-1].rstrip() + "\n",
        "source_case_id": case["case_id"],
        "rewritten": not lost,
        "fallback_reason": "; ".join(lost) or None,
    }


def run(source: Path = SOURCE, out: Path = OUT, concurrency: int = 4) -> list[dict]:
    if not source.exists():
        raise SystemExit(f"{source} not found; run the notes step first")
    v1 = [json.loads(line) for line in source.read_text().splitlines()]
    model_spec = json.loads(Path("models.json").read_text())["rewriter"]
    provider, model = model_spec.split("/", 1)
    base_url = json.loads(Path("models.json").read_text())["providers"][provider]["base_url"]
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = all((CACHE / f"{c['case_id']}.json").exists() for c in v1)
    headers = {} if cached else {"authorization": f"Bearer {api_key()}"}
    with httpx.Client(base_url=base_url, headers=headers, timeout=120) as client, ThreadPoolExecutor(concurrency) as pool:
        cases = list(pool.map(lambda c: rewrite_case(c, client, model), v1))
    notes.write(cases, out, bump_hint="bump VERSION in realism.py and clear data/cache/realism_v2")
    kept = sum(c["rewritten"] for c in cases)
    print(f"{len(cases)} test cases -> {out}: {kept} rewritten by {model_spec}, {len(cases) - kept} kept the template note")
    return cases
