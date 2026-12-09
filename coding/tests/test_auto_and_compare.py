"""Tests for compare.py statistics, the auto coder's schemas, and an end-to-end run of
Tool 2 + compare.py with a fake API client (no network, no key, scratch data folder)."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import auto_coder  # noqa: E402
import compare  # noqa: E402


def test_kappa_by_hand():
    # po = .75; marginals human 2/2, auto 1/3 -> pe = (2*1 + 2*3)/16 = .5; kappa = .5
    assert compare.cohen_kappa(["1", "1", "0", "0"], ["1", "0", "0", "0"]) == 0.5
    assert compare.cohen_kappa(["A", "A"], ["A", "A"]) is None      # undefined
    assert compare.cohen_kappa([], []) is None


def test_weighted_kappa():
    order = ["BRUTE", "PARTIAL", "STRUCT"]
    same = ["BRUTE", "PARTIAL", "STRUCT", "PARTIAL"]
    assert compare.weighted_kappa(same, same, order) == 1.0
    # one-step disagreements are penalised less than two-step ones
    near = compare.weighted_kappa(["BRUTE", "STRUCT", "PARTIAL", "BRUTE"],
                                  ["PARTIAL", "STRUCT", "PARTIAL", "BRUTE"], order)
    far = compare.weighted_kappa(["BRUTE", "STRUCT", "PARTIAL", "BRUTE"],
                                 ["STRUCT", "STRUCT", "PARTIAL", "BRUTE"], order)
    assert far < near < 1


def _box(i, cells="_"):
    c = ["_"] * 9 if cells == "_" else cells
    return {"box_id": i, "cells": c, "confidence": [0.9] * 9, "checked_sums": 0,
            "order_evidence": None, "notes": ""}


def test_transcription_validation():
    good = {"boxes": [_box(i) for i in range(1, 13)], "extra_boxes": [], "page_notes": ""}
    assert auto_coder.validate("transcribe", good) is None
    bad = json.loads(json.dumps(good))
    bad["boxes"][0]["cells"] = ["1"] * 8
    assert auto_coder.validate("transcribe", bad)
    bad = json.loads(json.dumps(good))
    bad["boxes"][0]["cells"][0] = "seven"
    assert auto_coder.validate("transcribe", bad)
    bad = json.loads(json.dumps(good))
    bad["boxes"] = bad["boxes"][:11]
    assert "1..12" in auto_coder.validate("transcribe", bad)


def test_codes_schema_matches_codebook():
    ws = auto_coder.codes_schema("worksheet")["properties"]
    assert "magic_sum_method" not in ws and "seed_15_evidence" in ws
    assert ws["seed_pairs"]["enum"] == auto_coder.codebook.SEED_PLACES
    wu = auto_coder.codes_schema("warmup")["properties"]
    assert "" in wu["wu_correct_q1"]["enum"]
    assert "pair_evidence" not in wu
    assert not set(ws) & set(wu)          # the passes never share a field


FAKE = r'''
import json, sys, types
sys.path.insert(0, sys.argv[1])
import auto_coder, store
calls = []

def reply(stage):
    if stage == "transcribe":
        boxes = [{"box_id": i, "cells": ["_"] * 9, "confidence": [0.95] * 9,
                  "checked_sums": 0, "order_evidence": None, "notes": ""} for i in range(1, 13)]
        boxes[1]["cells"] = ["9", "2", "4", "_", "5", "_", "_", "8", "1"]
        boxes[5]["cells"] = ["8", "1", "6", "3", "5", "7", "4", "9", "2"]
        boxes[5]["confidence"][4] = 0.4
        return {"boxes": boxes, "page_notes": "",
                "extra_boxes": [{"box_id": 0, "cells": ["2", "7", "6", "9", "5", "1", "4",
                                 "3", "8"], "confidence": [0.9] * 9, "checked_sums": 1,
                                 "order_evidence": None, "notes": "", "location": "margin"}]}
    if stage == "worksheet":
        return {"seed_15": "2", "seed_15_evidence": "box 2", "seed_center5": "PAGE",
                "seed_center5_evidence": "note: 5 in middle", "seed_pairs": "NO",
                "seed_pairs_evidence": "", "seed_rule": "NO", "seed_rule_evidence": "", "ws_notes": ""}
    return "not json"          # the warm-up always fails -> retried once, then UNK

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
                 "worksheet" if "WORKSHEET PASS" in system else "warmup")
        calls.append(stage)
        assert self.kw["output_config"]["format"]["type"] == "json_schema"
        if stage == "worksheet":     # never sees warm-up material
            texts = " ".join(c.get("text", "") for c in self.kw["messages"][0]["content"])
            assert "Back page" not in texts
        if stage == "warmup":        # never sees boxes or measures
            texts = " ".join(c.get("text", "") for c in self.kw["messages"][0]["content"])
            assert "transcription" not in texts and "measures" not in texts
        r = reply(stage)
        return Msg(r if isinstance(r, str) else json.dumps(r))

fake = types.SimpleNamespace(beta=types.SimpleNamespace(
    messages=types.SimpleNamespace(stream=lambda **kw: Stream(kw))))
auto_coder._client = fake
RUN = ["--students", "14", "--workers", "1", "--backend", "api", "--boxes", "model"]
auto_coder.main(RUN)
n1 = len(calls)
auto_coder.main(RUN)   # rerun: from cache, no calls
print(json.dumps({"calls": calls, "n1": n1}))
'''

# --boxes human: the human's finished boxes are copied, no transcription call.
FAKE_HUMAN = FAKE.split("RUN = [")[0] + '''
seen = []
_orig = Stream.get_final_message
def spy(self):
    seen.append(" ".join(c.get("text", "") for c in self.kw["messages"][0]["content"]))
    return _orig(self)
Stream.get_final_message = spy
r = store.load("human", "14")
r["boxes"][0]["cells"] = "2,7,6/9,5,1/4,3,8"
r["status"]["worksheet"] = "done"
store.save("human", r)
auto_coder.main(["--students", "14", "--workers", "1", "--backend", "api"])
print(json.dumps({"calls": calls, "ground_truth": any("ground truth" in t for t in seen)}))
'''


def test_end_to_end_with_fake_api():
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "CODING_DATA_DIR": d, "ANTHROPIC_API_KEY": "fake"}
        r = subprocess.run([sys.executable, "-c", FAKE, str(HERE)], env=env,
                           capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stderr[-3000:]
        out = json.loads(r.stdout.strip().splitlines()[-1])
        # transcribe, worksheet, warm-up twice (invalid JSON, one retry)
        assert out["calls"][:4] == ["transcribe", "worksheet", "warmup", "warmup"]
        # second run: transcribe + worksheet cached; the failed warm-up is tried again
        assert out["calls"][4:] == ["warmup", "warmup"]

        rec = json.loads((Path(d) / "auto" / "14.json").read_text())
        assert rec["codes"]["seed_15"] == "2"
        assert rec["codes"]["wu_q1"] == "UNK" and rec["status"]["warmup"] == "failed"
        assert rec["boxes"][12]["box_id"] == 13 and "margin" in rec["boxes"][12]["notes"]
        assert "low confidence: c5=5(0.40)" in rec["boxes"][5]["notes"]
        log = (Path(d) / "auto_runs" / "log.jsonl").read_text()
        assert "gave_up" in log
        with open(Path(d) / "output" / "students_auto.csv") as fh:
            header = fh.readline()
        assert "prompt_hash" in header and "n_shared_boxes" not in header
        assert (Path(d) / "output" / "auto_review.html").exists()

        # a human record for the same student, then compare.py
        code = (f"import sys; sys.path.insert(0, {str(HERE)!r}); import store, compare\n"
                "r = store.load('human', '14')\n"
                "r['boxes'][1]['cells'] = '9,2,4/_,5,_/_,8,7'\n"
                "r['boxes'][5]['cells'] = '8,1,6/3,5,7/4,9,2'\n"
                "r['codes'] = {'seed_15': '2', 'seed_center5': '2',\n"
                "              'wu_present': '1', 'wu_q1': 'PAIR', 'wu_q2': 'REUSE'}\n"
                "store.save('human', r); store.export('human'); compare.main([])\n")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                           text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        cmp = Path(d) / "output" / "compare"
        dis = (cmp / "disagreements.csv").read_text()
        assert "seed_center5,2,PAGE,note: 5 in middle" in dis
        cells = (cmp / "cell_disagreements.csv").read_text()
        assert "14,2,c9,7,1" in cells
        assert "14,13," in cells          # auto found a drawn grid the human didn't enter


def test_boxes_from_human_skip_transcription():
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "CODING_DATA_DIR": d, "ANTHROPIC_API_KEY": "fake"}
        r = subprocess.run([sys.executable, "-c", FAKE_HUMAN, str(HERE)], env=env,
                           capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stderr[-3000:]
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert "transcribe" not in out["calls"] and "worksheet" in out["calls"]
        assert out["ground_truth"]
        rec = json.loads((Path(d) / "auto" / "14.json").read_text())
        assert rec["boxes_source"] == "human"
        assert rec["boxes"][0]["cells"] == "2,7,6/9,5,1/4,3,8"
