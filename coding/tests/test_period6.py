"""Period 6: the student list built from sorter/period6_pages.csv, page orientation, and an
end-to-end Tool 2 run (fake API, scratch data folder) with the hint pass and filled_at_mid."""
import csv
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import store  # noqa: E402


def _p6():
    store.use_period("6")
    try:
        return store.students()
    finally:
        store.use_period("5")


def test_students_from_mapping():
    ss = {s["tracking"]: s for s in _p6()}
    with open(HERE.parent / "sorter" / "period6_pages.csv", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r["tracking"].strip()]
    assert set(ss) == {r["tracking"] for r in rows}
    for t, s in ss.items():
        assert s["front_file"], t
        files = [p["file"] for ps in s["pages_by_pass"].values() for p in ps]
        assert s["front_file"] in files
        assert s["has_hint"] == any(r["page"] == "hint" for r in rows if r["tracking"] == t)
    # the end-of-period front is the worksheet page; the darker duplicate shot is not used
    assert ss["2"]["front_file"] == "end_of_per/20261205_173533.jpg"
    assert ss["7"]["front_file"].startswith("first_checkpoint/")        # no end photo
    assert [p["label"] for p in ss["16"]["pages_by_pass"]["hint"]][0] == "Hint card"
    assert "hint" not in ss["15"]["pages_by_pass"] or not any(
        "Hint card" in p["label"] for p in ss["15"]["pages_by_pass"]["hint"])


def test_upright_from_reading_direction():
    line = lambda text, d: {"text": text, "dir": d, "box": [0, 0, 0.3, 0.02]}
    head = "Magic Square Lesson"
    assert store._upright(0, [line(head, [0.2, 0])]) == 0
    assert store._upright(0, [line(head, [-0.2, 0.01])]) == 2
    assert store._upright(0, [line(head, [0, 0.2])]) == 3          # reads downward
    assert store._upright(1, [line(head, [0, -0.2])]) == 2
    # another paper in the shot doesn't get a vote when the sheet's own text is found
    other = [line("Calculate: 1+2+3", [0, 0.3])] * 3
    assert store._upright(0, other + [line(head, [-0.1, 0])], "front") == 2
    assert store._upright(0, [], "front") == 0                     # scrap: unchanged


FAKE = r"""
import json, sys, types
sys.path.insert(0, sys.argv[1])
import auto_coder
calls = []

def reply(stage):
    if stage == "transcribe":
        boxes = [{"box_id": i, "cells": ["_"] * 9, "confidence": [0.95] * 9, "checked_sums": 0,
                  "order_evidence": None, "notes": "", "filled_at_mid": "0"}
                 for i in range(1, 13)]
        boxes[0]["cells"] = ["8", "1", "6", "3", "5", "7", "4", "9", "2"]
        boxes[0]["filled_at_mid"] = "1"
        boxes[11]["filled_at_mid"] = "?"
        return {"boxes": boxes, "extra_boxes": [], "page_notes": ""}
    if stage == "worksheet":
        return {"seed_15": "1", "seed_15_evidence": "box 1", "seed_center5": "1",
                "seed_center5_evidence": "box 1", "seed_pairs": "1", "seed_pairs_evidence": "",
                "seed_rule": "NO",
                "seed_rule_evidence": "", "ws_notes": ""}
    return {"hint_version": "A", "hint_version_evidence": "top right", "hint_used": "1",
            "hint_used_evidence": "ticked", "hint_helped": "0", "hint_helped_evidence": "empty",
            "hint_calc": "PAIR", "hint_calc_evidence": "arcs", "hint_correct": "1",
            "hint_correct_evidence": "45", "hint_notes": ""}

class Msg:
    def __init__(self, text):
        self.content = [types.SimpleNamespace(type="text", text=text)]
        self.stop_reason, self.stop_details, self.model = "end_turn", None, "fake-model"
        self.usage = types.SimpleNamespace(model_dump=lambda: {})
        self._request_id = "req_fake"
    def model_dump_json(self, indent=None):
        return json.dumps({"text": self.content[0].text})

class Stream:
    def __init__(self, kw): self.kw = kw
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def get_final_message(self):
        system = self.kw["system"]
        stage = ("transcribe" if system.startswith("You are transcribing") else
                 "worksheet" if "WORKSHEET PASS" in system else "hint")
        assert "HINT PASS" in system or stage != "hint"
        texts = " ".join(c.get("text", "") for c in self.kw["messages"][0]["content"])
        calls.append((stage, texts.count("Mid-period photo"), "Hint card" in texts))
        if stage == "hint":
            assert "transcription" not in texts and "measures" not in texts
        return Msg(json.dumps(reply(stage)))

auto_coder._client = types.SimpleNamespace(beta=types.SimpleNamespace(
    messages=types.SimpleNamespace(stream=lambda **kw: Stream(kw))))
auto_coder.main(["--period", "6", "--students", "16,15", "--workers", "1", "--backend", "api"])
print(json.dumps({"calls": calls}))
"""


def test_end_to_end_period6_with_fake_api():
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "CODING_DATA_DIR": d, "ANTHROPIC_API_KEY": "fake"}
        r = subprocess.run([sys.executable, "-c", FAKE, str(HERE)], env=env,
                           capture_output=True, text=True, timeout=900)
        assert r.returncode == 0, r.stderr[-3000:]
        calls = json.loads(r.stdout.strip().splitlines()[-1])["calls"]
        stages = [c[0] for c in calls]
        # 16 has a hint card (3 calls); 15 has none (no hint call)
        assert stages.count("transcribe") == 2 and stages.count("worksheet") == 2
        assert stages.count("hint") == 1
        assert all(n >= 1 for s, n, _ in calls if s in ("transcribe", "worksheet"))
        assert any(s == "worksheet" and hint for s, _, hint in calls)

        rec16 = json.loads((Path(d) / "auto" / "16.json").read_text())
        assert rec16["codes"]["hint_version"] == "A" and rec16["codes"]["hint_calc"] == "PAIR"
        assert rec16["boxes"][0]["filled_at_mid"] == "1"
        rec15 = json.loads((Path(d) / "auto" / "15.json").read_text())
        assert rec15["codes"]["hint_used"] == "" and rec15["status"]["hint"] == "done"
        with open(Path(d) / "output" / "boxes_auto.csv") as fh:
            boxes = list(csv.DictReader(fh))
        assert {b["filled_at_mid"] for b in boxes} >= {"1", "0", "?"}
        with open(Path(d) / "output" / "students_auto.csv") as fh:
            stu = {r["tracking"]: r for r in csv.DictReader(fh)}
        assert stu["16"]["hint_card"] == "1" and stu["15"]["hint_card"] == "0"
        assert stu["16"]["n_boxes_mid"] == "1"
        assert "wu_q1" not in stu["16"]


def test_seed_phase_before_or_after_groups():
    store.use_period("6")
    try:
        rec = store.blank_record(store.student("16"))
        rec["boxes"][0].update(cells="2,_,_/_,_,_/_,_,8", filled_at_mid="1")  # box_order 1
        rec["boxes"][2].update(cells="8,1,6/3,5,7/4,9,2", filled_at_mid="0")  # box_order 2
        rec["boxes"][4].update(cells="_,_,_/_,5,_/_,_,_", filled_at_mid="?")  # box_order 3
        rec["codes"] = {"seed_15": "PAGE", "seed_center5": "2", "seed_pairs": "1"}
        d = store.compute("human", rec)["16"]["derived"]
        assert (d["seed_pairs_phase"], d["seed_center5_phase"], d["seed_15_phase"]) == \
            ("ALONE", "GROUP", "")
        rec["codes"]["seed_center5"] = "3"
        assert store.derived(rec)["seed_center5_phase"] == "?"
    finally:
        store.use_period("5")
