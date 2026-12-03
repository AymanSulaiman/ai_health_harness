import itertools

import pytest
from ai_health_harness import realism
from test_notes import ALL_TRAPS, RECORD, render


def case(*traps: str) -> dict:
    return {"case_id": "v1-001", "note": render(*traps), "categories": sorted(traps), "ground_truth": RECORD}


@pytest.mark.parametrize("traps", [t for n in range(len(ALL_TRAPS) + 1) for t in itertools.combinations(ALL_TRAPS, n)])
def test_the_template_note_passes_its_own_guard(traps):
    c = case(*traps)
    assert realism.guard(c["note"], realism.requirements(c)) == []


def test_a_natural_rewrite_passes():
    c = case("discontinued_med", "dose_change", "abbreviations", "buried_allergy")
    need = realism.requirements(c)
    meds = "\n".join(line for line in c["note"].splitlines() if line.startswith("- "))
    rewrite = (
        "Pt here for f/u, feeling OK. She stopped Naproxen 220 MG Oral Tablet a while back.\n"
        f"PMH: HTN; Anemia\n{meds}\n"
        "Says she reacts to shellfish and mold, avoids them.\n"
        "A/P: Decrease lisinopril 10 MG Oral Tablet to 1 tablet BID. RTC 3 mo."
    )
    assert realism.guard(rewrite, need) == []


@pytest.mark.parametrize(
    ("traps", "old", "new", "lost"),
    [
        ((), "lisinopril 10 MG Oral Tablet, 1 tablet, twice daily", "lisinopril 10 MG Oral Tablet, twice daily", "medication lisinopril"),
        ((), "Anemia", "low blood count", "condition Anemia"),
        ((), "shellfish", "seafood", "allergy shellfish"),
        (("discontinued_med",), "which has since been stopped", "which she still takes", "stopped medication"),
        (("dose_change",), "to 1 tablet", "to one tab", "the plan's new dose"),
        (("abbreviations",), "BID", "twice daily", "abbreviation BID"),
    ],
)
def test_a_lost_fact_or_trap_is_caught(traps, old, new, lost):
    c = case(*traps)
    assert old in c["note"]
    note = c["note"].replace(old, new).replace("Was previously taking", "Takes")
    found = realism.guard(note, realism.requirements(c))
    assert any(f.startswith(lost) for f in found), found


def test_an_allergies_section_added_to_a_buried_allergy_is_caught():
    c = case("buried_allergy")
    found = realism.guard(c["note"] + "\nAllergies: shellfish, mold\n", realism.requirements(c))
    assert any("no Allergies section" in f for f in found)


def test_a_failing_rewrite_is_retried_then_falls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(realism, "CACHE", tmp_path)
    c = case("abbreviations")
    replies = iter(["a short note that lost everything", "still lost"])
    monkeypatch.setattr(realism, "chat", lambda *a: next(replies))
    out = realism.rewrite_case(c, client=object(), model="m")
    assert (out["case_id"], out["dataset_version"], out["source_case_id"]) == ("v2-001", "v2", "v1-001")
    assert out["rewritten"] is False and out["note"] == c["note"] and "medication" in out["fallback_reason"]
    # the replies are cached, so a rerun needs no model
    assert realism.rewrite_case(c, client=None, model="m") == out
