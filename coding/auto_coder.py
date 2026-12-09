"""Tool 2: the automated coder. Writes the same records and CSVs as Tool 1, with coder = auto.

Period 6 (--period 6) has a hint pass instead of the warm-up pass, sends the mid-period
photos (for filled_at_mid and the order of evidence), the hint card and the back of the
worksheet as well, and uses the *_p6 prompts and the "period6" block of auto_config.json.

Per student:
  1. page_prep: header blanked, deskewed, 12 grid crops (saved for auditing)
  2. transcribe: full front page + grid crops -> boxes (cells, per-cell confidence,
     checked_sums, order evidence, notes, student-drawn grids 13+)
  3. worksheet pass: front page + transcription + computed measures -> seed codes, evidence (never sees the warm-up)
  4. warm-up pass: back + front pages -> warm-up codes, evidence (never sees the boxes,
     measures or worksheet codes)

Prompts are the files in prompts/ (codebook sections verbatim); model and settings are
in auto_config.json. Every raw API response is saved, results are cached on disk so a
rerun never re-bills, and every response is validated against the schema: an invalid
one is retried once, then the affected codes are set to UNK and the failure is logged.

    python3 coding/auto_coder.py --pilot               # the pilot students in the config
    python3 coding/auto_coder.py --students 8,14
    python3 coding/auto_coder.py                       # everyone
    python3 coding/auto_coder.py --pilot --repeat 2    # second run for self-consistency
    python3 coding/auto_coder.py --pilot --dry-run     # prepare pages and requests, no API
    python3 coding/auto_coder.py --period 6 --pilot    # period 6

Needs ANTHROPIC_API_KEY in the environment (except for --dry-run).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import jsonschema

import codebook
import measures as M
import page_prep
import store

HERE = Path(__file__).resolve().parent
PROMPTS = HERE / "prompts"
RUNS = store.DATA_DIR / "auto_runs"
STAGES = ["transcribe"] + codebook.PERIOD_PASSES[store.PERIOD]
FALLBACK_BETA = "server-side-fallback-2026-07-01"
_log_lock = threading.Lock()


def use_period(period: str) -> None:
    global RUNS, STAGES
    store.use_period(period)
    RUNS = store.DATA_DIR / "auto_runs"
    STAGES = ["transcribe"] + codebook.PERIOD_PASSES[store.PERIOD]


def load_config() -> dict:
    """auto_config.json; for period 6 its "period6" block replaces prompts and pilot."""
    cfg = json.loads((HERE / "auto_config.json").read_text())
    over = cfg.pop("period6", {})
    if store.PERIOD == "6":
        cfg.update(over)
    return cfg


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(event: dict):
    RUNS.mkdir(parents=True, exist_ok=True)
    with _log_lock, open(RUNS / "log.jsonl", "a") as fh:
        fh.write(json.dumps({"time": now(), **event}) + "\n")


def sha(obj) -> str:
    data = obj if isinstance(obj, bytes) else json.dumps(obj, sort_keys=True).encode()
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- schemas

CELL_RE = r"^([0-9]{1,2}|_|\?)$"


def _box_props(extra: bool) -> tuple[dict, list]:
    props = {
        "box_id": {"type": "integer"},
        "cells": {"type": "array", "items": {"type": "string"}},
        "confidence": {"type": "array", "items": {"type": "number"}},
        "checked_sums": {"type": "integer", "enum": [0, 1]},
        "order_evidence": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "notes": {"type": "string"},
    }
    if store.PERIOD == "6":
        props["filled_at_mid"] = {"type": "string", "enum": codebook.FILLED_AT_MID + [""]}
    if extra:
        props["location"] = {"type": "string"}
    return props, list(props)


def transcribe_schema() -> dict:
    """The schema sent to the API (kept to features structured outputs supports)."""
    bp, br = _box_props(False)
    ep, er = _box_props(True)
    obj = lambda p, r: {"type": "object", "properties": p, "required": r,
                        "additionalProperties": False}
    return obj({"boxes": {"type": "array", "items": obj(bp, br)},
                "extra_boxes": {"type": "array", "items": obj(ep, er)},
                "page_notes": {"type": "string"}},
               ["boxes", "extra_boxes", "page_notes"])


def _strict_transcribe_schema() -> dict:
    """The same schema with the length and format checks done locally."""
    s = json.loads(json.dumps(transcribe_schema()))
    for key in ("boxes", "extra_boxes"):
        it = s["properties"][key]["items"]["properties"]
        it["cells"].update({"minItems": 9, "maxItems": 9,
                            "items": {"type": "string", "pattern": CELL_RE}})
        it["confidence"].update({"minItems": 9, "maxItems": 9,
                                 "items": {"type": "number", "minimum": 0, "maximum": 1}})
    return s


def evidence_name(f: dict) -> str | None:
    if f.get("evidence"):
        return f["evidence"]
    return None if f["type"] == "text" else f"{f['name']}_evidence"


def allowed(f: dict) -> list[str]:
    vals = list(f["values"])
    if f["values"] is codebook.CORRECT_45 or f.get("blank_ok"):
        vals.append("")          # blank = no answer / no hint card
    return vals


def codes_schema(pass_: str) -> dict:
    props = {}
    for f in codebook.fields(store.PERIOD):
        if f["pass"] != pass_:
            continue
        if f["type"] == "enum":
            props[f["name"]] = {"type": "string", "enum": allowed(f)}
        elif f["type"] == "int":
            props[f["name"]] = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
        else:
            props[f["name"]] = {"type": "string"}
        ev = evidence_name(f)
        if ev:
            props[ev] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


def schema_for(stage: str) -> dict:
    return transcribe_schema() if stage == "transcribe" else codes_schema(stage)


def validate(stage: str, data: dict) -> str | None:
    """None if valid, else the reason."""
    try:
        jsonschema.validate(data, _strict_transcribe_schema() if stage == "transcribe"
                            else codes_schema(stage))
    except jsonschema.ValidationError as e:
        return f"{e.message} at {'/'.join(map(str, e.absolute_path))}"
    if stage == "transcribe":
        ids = sorted(b["box_id"] for b in data["boxes"])
        if ids != list(range(1, 13)):
            return f"printed boxes must be 1..12 once each, got {ids}"
    return None


# ---------------------------------------------------------------- prompts

def system_prompt(stage: str, cfg: dict) -> str:
    return "\n\n---\n\n".join((PROMPTS / f).read_text().strip() for f in cfg["prompts"][stage])


def stage_settings(stage: str, cfg: dict) -> dict:
    api = cfg["backend"] == "api"
    return {"backend": cfg["backend"], "model": cfg["model"], "effort": cfg["effort"][stage],
            "max_tokens": cfg["max_tokens"] if api else None,
            "fallbacks": cfg.get("fallbacks") if api else None,
            "system": system_prompt(stage, cfg), "schema": schema_for(stage)}


def prompt_hash(cfg: dict) -> str:
    """One hash over every stage's model, settings, prompt text and schema."""
    return sha({s: stage_settings(s, cfg) for s in STAGES})[:12]


# ---------------------------------------------------------------- message content

def _img(path: Path) -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.standard_b64encode(path.read_bytes())
                                        .decode()}}


def _txt(s: str) -> dict:
    return {"type": "text", "text": s}


def _mids(t: str) -> list[Path]:
    return sorted(page_prep.out_dir(t).glob("mid_*.jpg"))


def _p6_extras(t: str, which: tuple) -> list:
    """Period 6 photos besides the front, labelled, in the order given."""
    d, content = page_prep.out_dir(t), []
    for key in which:
        if key == "mid":
            for i, p in enumerate(_mids(t), start=1):
                content += [_txt(f"Mid-period photo {i} of the same front (labels whited "
                                 f"out):"), _img(p)]
        elif (d / f"{key}.jpg").exists():
            label = {"hint": "Hint card (header whited out):", "hint_back": "Back of the hint "
                     "card:", "back": "Back of the worksheet (reflection sheet; header "
                     "whited out):"}[key]
            content += [_txt(label), _img(d / f"{key}.jpg")]
    return content


def transcribe_content(t: str, prep: dict) -> list:
    d = page_prep.out_dir(t)
    content = [_txt("Full front page (header whited out):"), _img(d / "front.jpg")]
    grids = prep["pages"].get("front", {}).get("grids")
    if grids:
        for g in grids:
            content += [_txt(f"Box {g['box_id']}:"), _img(d / f"box_{g['box_id']:02d}.jpg")]
        content.append(_txt("Transcribe printed boxes 1–12 from the crops (use the full page "
                            "for context), then any student-drawn grids from the full page."))
    else:
        content.append(_txt("The grids could not be cropped automatically on this page. "
                            "Read printed boxes 1–12 from the full page, then any "
                            "student-drawn grids."))
    if store.PERIOD == "6":
        mids = _p6_extras(t, ("mid",))
        content += mids or [_txt("No mid-period photo for this student: use \"\" for "
                                 "filled_at_mid.")]
    return content


def boxes_table(rec: dict) -> str:
    boxes, _ = store.to_boxes(rec)
    M.annotate(boxes)
    lines = []
    for b in sorted(boxes, key=lambda b: b.box_id):
        if not b.filled:
            lines.append(f"Box {b.box_id}: empty")
            continue
        flags = [n for n, v in (("invalid", b.flag_invalid), ("copy", b.flag_copy)) if v]
        cells = M.format_cells(b.cells)
        rows = cells.split("/")
        lines.append(f"Box {b.box_id} (box_order {b.box_order}, {b.order_source}): "
                     f"{rows[0]} / {rows[1]} / {rows[2]}; checked_sums={b.checked_sums}"
                     + (f"; flags: {', '.join(flags)}" if flags else "")
                     + (f"; notes: {b.notes}" if b.notes else ""))
    return "\n".join(lines)


def measures_text(rec: dict) -> str:
    boxes, _ = store.to_boxes(rec)
    m = M.student_measures(boxes)
    return "\n".join(f"{k} = {'' if m.get(k) is None else round(m[k], 3)}   "
                     f"({codebook.MEASURE_TEXT[k]})" for k in codebook.MEASURE_COLUMNS)


BOX_SOURCE_TEXT = {
    "human": "Box transcription, entered by the human researcher from the original page. It is "
             "the ground truth: take the digits, the box order and checked_sums as correct and "
             "do not re-read the grids.",
    "model": "Box transcription, made in an earlier automated step. Treat it as the reading of "
             "the grids, but you may mention in evidence if the page clearly disagrees with it.",
}


def human_boxes(t: str) -> list[dict] | None:
    """The human coder's boxes for this student, or None if the worksheet pass isn't done."""
    try:
        rec = store.load("human", t)
    except KeyError:
        return None
    if rec["status"].get("worksheet") != "done":
        return None
    return [{k: v for k, v in b.items() if k != "coder"} for b in rec["boxes"]]


def worksheet_content(t: str, rec: dict) -> list:
    d = page_prep.out_dir(t)
    extras = _p6_extras(t, ("mid", "hint", "hint_back", "back")) if store.PERIOD == "6" else []
    return [_txt("Worksheet front page (header whited out):"), _img(d / "front.jpg"), *extras,
            _txt(BOX_SOURCE_TEXT[rec.get("boxes_source", "model")] + "\n"
                 "(cells c1,c2,c3 / c4,c5,c6 / c7,c8,c9; _ = blank, "
                 "? = illegible):\n" + boxes_table(rec)),
            _txt("Computed measures (section 3.3):\n" + measures_text(rec)),
            _txt("Code the worksheet pass for this student.")]


def warmup_content(t: str) -> list:
    d = page_prep.out_dir(t)
    content = []
    if (d / "back.jpg").exists():
        content += [_txt("Back page (header whited out):"), _img(d / "back.jpg")]
    else:
        content.append(_txt("The back page is missing for this student."))
    content += [_txt("Front page (header whited out):"), _img(d / "front.jpg"),
                _txt("Code the warm-up pass for this student.")]
    return content


def hint_content(t: str) -> list:
    d = page_prep.out_dir(t)
    return [*_p6_extras(t, ("hint", "hint_back")),
            _txt("Worksheet front page at the end of the period (header whited out):"),
            _img(d / "front.jpg"), *_p6_extras(t, ("back",)),
            _txt("Code the hint pass for this student.")]


def no_hint_codes() -> dict:
    """A student with no hint card: hint codes blank, no model call."""
    out = {}
    for f in codebook.fields("6"):
        if f["pass"] == "hint":
            out[f["name"]] = "no hint card among this student's photos" \
                if f["name"] == "hint_notes" else ""
            if evidence_name(f):
                out[evidence_name(f)] = "no hint card"
    return out


def content_digest(content: list) -> str:
    """Hash of the message content (image bytes included) for the cache key."""
    return sha([c.get("text") or sha(c["source"]["data"].encode()) for c in content])


def redacted(content: list) -> list:
    return [c if c["type"] == "text" else {"type": "image", "bytes_sha256":
                                           sha(c["source"]["data"].encode())[:16]}
            for c in content]


# ---------------------------------------------------------------- sending requests

class MissingBoxes(Exception):
    """--boxes human, but the human coder hasn't finished this student's boxes."""


class StopRun(Exception):
    """Stop the whole run (not signed in, usage limit reached, bad request). Calls that
    finished are cached, so running the same command again picks up where it stopped."""


# ---- backend "claude_code": headless Claude Code, billed to your Claude plan

_claude_bin = None


def _version(path: str) -> tuple:
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True,
                             timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in m.groups()) if m else ()


def claude_binary(cfg: dict) -> str:
    """The newest Claude Code found on this machine (or claude_code_path from the config)."""
    global _claude_bin
    if _claude_bin:
        return _claude_bin
    if cfg.get("claude_code_path"):
        _claude_bin = os.path.expanduser(cfg["claude_code_path"])
        return _claude_bin
    home = Path.home()
    cands = [str(p) for pat in (".vscode/extensions/anthropic.claude-code-*/resources/"
                                "native-binary/claude",
                                ".cursor/extensions/anthropic.claude-code-*/resources/"
                                "native-binary/claude",
                                ".local/share/claude/versions/*")
             for p in home.glob(pat) if p.is_file()]
    if shutil.which("claude"):
        cands.append(shutil.which("claude"))
    ranked = sorted(((_version(c), c) for c in cands), reverse=True)
    if not ranked or not ranked[0][0]:
        raise StopRun("Claude Code not found. Set claude_code_path in auto_config.json.")
    _claude_bin = ranked[0][1]
    return _claude_bin


def _request_claude_code(st: dict, content: list, cfg: dict, raw_path: Path):
    """One request through `claude -p`. Returns (data, served_model, error, usage)."""
    binary = claude_binary(cfg)
    cmd = [binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
           "--verbose", "--json-schema", json.dumps(st["schema"]),
           "--system-prompt", st["system"], "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--model", st["model"], "--effort", st["effort"]]
    # Without these variables Claude Code uses your Claude sign-in (your plan), never
    # pay-per-use API billing.
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    workdir = RUNS / "cli_workdir"          # empty folder: no project files or memory
    workdir.mkdir(parents=True, exist_ok=True)
    msg = {"type": "user", "message": {"role": "user", "content": content}}
    try:
        r = subprocess.run(cmd, input=json.dumps(msg) + "\n", capture_output=True, text=True,
                           env=env, cwd=workdir, timeout=cfg.get("cli_timeout", 1500))
    except subprocess.TimeoutExpired:
        return None, None, "Claude Code timed out", {}
    raw_path.write_text(r.stdout + (f"\n{json.dumps({'stderr': r.stderr})}" if r.stderr
                                    else ""))
    result, served = None, None
    for line in r.stdout.splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") == "assistant":
            m = (ev.get("message") or {}).get("model")
            if m and not m.startswith("<"):
                served = m
        elif ev.get("type") == "result":
            result = ev
    if result is None:
        return None, served, f"no result from Claude Code (exit {r.returncode}): " \
                             f"{r.stderr.strip()[-300:]}", {}
    usage = {"modelUsage": result.get("modelUsage"), "claude_code": binary,
             "session_id": result.get("session_id")}
    if result.get("is_error"):
        text = str(result.get("result") or result.get("subtype"))
        if result.get("api_error_status") in (400, 401, 403, 404, 429) or re.search(
                r"usage limit|rate limit|log ?in|not logged|auth|credit|does not support",
                text, re.I):
            raise StopRun(f"Claude Code: {text}")
        return None, served, f"Claude Code error: {text}", usage
    data = result.get("structured_output")
    if data is None:
        try:
            data = json.loads(result.get("result") or "")
        except json.JSONDecodeError as e:
            return None, served, f"invalid JSON: {e}", usage
    return data, served, None, usage


# ---- backend "api": the Claude API with ANTHROPIC_API_KEY (pay per use)

_client = None


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()       # reads ANTHROPIC_API_KEY
    return _client


def _request_api(st: dict, content: list, cfg: dict, raw_path: Path):
    import anthropic
    kwargs = dict(model=st["model"], max_tokens=st["max_tokens"], system=st["system"],
                  messages=[{"role": "user", "content": content}],
                  thinking={"type": "adaptive"},
                  output_config={"effort": st["effort"],
                                 "format": {"type": "json_schema", "schema": st["schema"]}})
    if st["fallbacks"]:
        kwargs.update(betas=[FALLBACK_BETA], fallbacks=st["fallbacks"])
    try:
        with client().beta.messages.stream(**kwargs) as s:
            msg = s.get_final_message()
    except anthropic.APIStatusError as e:
        if e.status_code in (400, 401, 403, 404):
            raise StopRun(f"API error {e.status_code}: {e.message}")
        return None, None, f"API error {e.status_code}: {e.message}", {}
    except anthropic.APIConnectionError as e:
        return None, None, f"connection error: {e}", {}
    raw_path.write_text(msg.model_dump_json(indent=1))
    usage = {"usage": msg.usage.model_dump(), "request_id": msg._request_id}
    if msg.stop_reason != "end_turn":
        error = f"stop_reason {msg.stop_reason}"
        if msg.stop_reason == "refusal" and msg.stop_details:
            error += f" ({msg.stop_details.category})"
        return None, msg.model, error, usage
    text = next((b.text for b in msg.content if b.type == "text"), "")
    try:
        return json.loads(text), msg.model, None, usage
    except json.JSONDecodeError as e:
        return None, msg.model, f"invalid JSON: {e}", usage


# ---- shared: cache, raw responses, validation, retry once, then UNK

def call(stage: str, t: str, content: list, cfg: dict, rep: int, force: bool,
         dry: bool) -> dict:
    """Returns {"data": parsed JSON or None, "model": served model, "error": str|None}."""
    st = stage_settings(stage, cfg)
    key = sha({**st, "content": content_digest(content), "rep": rep if rep > 1 else None})[:20]
    cache = RUNS / "cache" / stage / f"{t}__{key}.json"
    if dry:
        p = RUNS / "dry_run" / f"{t}_{stage}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"settings": {k: v for k, v in st.items() if k != "system"},
                                 "system": st["system"], "content": redacted(content)},
                                indent=1))
        return {"data": None, "model": None, "error": "dry run", "cached": False}
    if cache.exists() and not force:
        return {**json.loads(cache.read_text()), "cached": True}

    request = _request_claude_code if st["backend"] == "claude_code" else _request_api
    raw_dir = RUNS / "raw" / t
    raw_dir.mkdir(parents=True, exist_ok=True)
    error, served = None, None
    for attempt in (1, 2):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        ext = "jsonl" if st["backend"] == "claude_code" else "json"
        raw_path = raw_dir / f"{stage}_r{rep}_a{attempt}_{stamp}.{ext}"
        data, served, error, usage = request(st, content, cfg, raw_path)
        if error is None:
            error = validate(stage, data) if isinstance(data, dict) else "not a JSON object"
        if error is None:
            result = {"data": data, "model": served, "error": None, "usage": usage,
                      "raw": str(raw_path.relative_to(RUNS))}
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(result, indent=1))
            return {**result, "cached": False}
        log({"tracking": t, "stage": stage, "attempt": attempt, "error": error})
    log({"tracking": t, "stage": stage, "gave_up": True, "error": error,
         "action": "marked UNK"})
    return {"data": None, "model": served, "error": error, "cached": False}


# ---------------------------------------------------------------- results -> record

def cells_str(cells: list[str]) -> str:
    return "/".join(",".join(cells[i:i + 3]) for i in (0, 3, 6))


def apply_transcription(rec: dict, data: dict | None, cfg: dict):
    if data is None:
        rec["boxes"] = store.blank_record({"tracking": rec["tracking"]})["boxes"]
        for b in rec["boxes"]:
            b["notes"] = "AUTO TRANSCRIPTION FAILED"
        return
    out = []
    items = sorted(data["boxes"], key=lambda b: b["box_id"]) + [
        {**b, "box_id": 13 + i} for i, b in enumerate(data["extra_boxes"])]
    for b in items:
        notes = [b["notes"].strip()] if b["notes"].strip() else []
        if b.get("location"):
            notes.insert(0, f"student-drawn grid, {b['location'].strip()}")
        low = [f"c{i + 1}={c}({p:.2f})" for i, (c, p) in
               enumerate(zip(b["cells"], b["confidence"])) if p < cfg["low_confidence"]]
        if low:
            notes.append("low confidence: " + " ".join(low))
        out.append({"box_id": b["box_id"], "cells": cells_str(b["cells"]),
                    "box_order": b["order_evidence"],
                    "order_source": "evidence" if b["order_evidence"] is not None
                    else "default",
                    "checked_sums": b["checked_sums"], "notes": "; ".join(notes),
                    "confidence": b["confidence"],
                    **({"filled_at_mid": b.get("filled_at_mid", "")}
                       if store.PERIOD == "6" else {})})
    rec["boxes"] = out
    rec["page_notes"] = data["page_notes"]


def unk_codes(pass_: str, error: str) -> tuple[dict, dict]:
    codes, ev = {}, {}
    for f in codebook.fields(store.PERIOD):
        if f["pass"] != pass_:
            continue
        if f["type"] == "enum":
            codes[f["name"]] = "UNK" if "UNK" in f["values"] else ""
        elif f["type"] == "int":
            codes[f["name"]] = ""
        else:
            codes[f["name"]] = f"AUTO CODING FAILED: {error}" if f["name"].endswith("notes") \
                else ""
        if evidence_name(f):
            ev[evidence_name(f)] = f"AUTO CODING FAILED: {error}"
    return codes, ev


def apply_codes(rec: dict, pass_: str, data: dict | None, error: str | None):
    if data is None:
        codes, ev = unk_codes(pass_, error or "no result")
    else:
        codes, ev = {}, {}
        for f in codebook.fields(store.PERIOD):
            if f["pass"] != pass_:
                continue
            v = data[f["name"]]
            codes[f["name"]] = "" if v is None else str(v) if f["type"] == "int" else v
            e = evidence_name(f)
            if e:
                ev[e] = data[e]
    for f in codebook.fields(store.PERIOD):
        if f["pass"] == pass_:
            rec["codes"][f["name"]] = codes[f["name"]]
            if f.get("evidence"):        # evidence columns that exist in the CSV schema
                rec["codes"][f["evidence"]] = ev[f["evidence"]]
    rec.setdefault("auto_evidence", {}).update(ev)
    rec["status"][pass_] = "done" if data is not None else "failed"


# ---------------------------------------------------------------- one student

def pass_content(pass_: str, t: str) -> list:
    return warmup_content(t) if pass_ == "warmup" else hint_content(t)


def code_student(t: str, cfg: dict, rep: int, force: bool, dry: bool,
                 boxes: str = "model") -> dict:
    prep = page_prep.prepare(t, cfg)
    passes = codebook.PERIOD_PASSES[store.PERIOD]
    rec = {"tracking": t, "boxes": [], "codes": {},
           "status": {p: "not_started" for p in passes},
           "codebook_version": codebook.CODEBOOK_VERSION, "prompt_hash": prompt_hash(cfg),
           "prep_flags": prep["flags"], "repeat": rep}
    models, errors, cached = set(), {}, []
    s = store.student(t) or {}
    no_hint = store.PERIOD == "6" and not s.get("has_hint")

    if boxes == "human":
        # the human's boxes are the ground truth: no transcription call
        hb = human_boxes(t)
        if hb is None:
            raise MissingBoxes(f"{t}: no finished human worksheet pass to take the boxes from")
        rec["boxes"], rec["boxes_source"] = hb, "human"
        r = {"data": True, "model": None, "error": None, "cached": True}
    else:
        rec["boxes_source"] = "model"
        r = call("transcribe", t, transcribe_content(t, prep), cfg, rep, force, dry)
    if dry and boxes == "human":
        call("worksheet", t, worksheet_content(t, rec), cfg, rep, force, dry)
        for p in passes[1:]:
            if not (p == "hint" and no_hint):
                call(p, t, pass_content(p, t), cfg, rep, force, dry)
        return rec
    if dry:
        # the worksheet request needs a transcription; show it with empty boxes
        rec["boxes"] = store.blank_record({"tracking": t})["boxes"]
        call("worksheet", t, worksheet_content(t, rec), cfg, rep, force, dry)
        for p in passes[1:]:
            if not (p == "hint" and no_hint):
                call(p, t, pass_content(p, t), cfg, rep, force, dry)
        return rec
    if boxes != "human":
        apply_transcription(rec, r["data"], cfg)
    models.add(r["model"]); cached.append(r["cached"])
    if r["error"]:
        errors["transcribe"] = r["error"]

    if r["data"] is not None:
        w = call("worksheet", t, worksheet_content(t, rec), cfg, rep, force, dry)
    else:
        w = {"data": None, "model": None, "error": "transcription failed", "cached": False}
    apply_codes(rec, "worksheet", w["data"], w["error"])
    models.add(w["model"]); cached.append(w["cached"])
    if w["error"]:
        errors["worksheet"] = w["error"]

    for p in passes[1:]:
        if p == "hint" and no_hint:
            apply_codes(rec, p, no_hint_codes(), None)
            continue
        u = call(p, t, pass_content(p, t), cfg, rep, force, dry)
        apply_codes(rec, p, u["data"], u["error"])
        models.add(u["model"]); cached.append(u["cached"])
        if u["error"]:
            errors[p] = u["error"]

    rec["model"] = "+".join(sorted(m for m in models if m)) or cfg["model"]
    rec["auto_errors"] = errors
    rec["all_cached"] = all(cached)
    return rec


# ---------------------------------------------------------------- review page

def review_page(recs: list[dict], path: Path):
    """A static HTML page: crops beside transcriptions, then every code with evidence."""
    css = """body{font:14px -apple-system,sans-serif;margin:24px;color:#1d1d1f}
    h2{margin-top:40px;border-top:2px solid #333;padding-top:12px}
    .boxes{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
    .b{border:1px solid #ddd;border-radius:8px;padding:8px}
    .b img{display:block;max-width:230px;margin:4px auto} table.g{border-collapse:collapse;margin:6px auto}
    table.g td{width:30px;height:30px;border:1px solid #999;text-align:center;font-size:17px}
    td.lo{background:#fff1c2} .n{color:#666;font-size:12px}
    table.c{border-collapse:collapse;width:100%} table.c td{border-top:1px solid #eee;
    padding:5px 8px;vertical-align:top} table.c td:first-child{font-weight:600;width:180px}
    .pages img{max-height:420px;margin-right:10px;border:1px solid #ccc}
    .flag{color:#b3261e}"""
    out = [f"<!DOCTYPE html><meta charset=utf-8><title>Auto coder review</title>"
           f"<style>{css}</style><h1>Automated coder: review</h1>"
           f"<p>Crops and pages are exactly what was sent to the model. Yellow cells have "
           f"confidence below the threshold.</p>"]
    e = html.escape
    for rec in recs:
        t = rec["tracking"]
        d = Path("../auto_runs/pages") / t
        out.append(f"<h2>Student {e(t)}</h2>")
        for f in rec.get("prep_flags", []):
            out.append(f"<p class=flag>Page prep: {e(f)}</p>")
        for k, v in rec.get("auto_errors", {}).items():
            out.append(f"<p class=flag>{e(k)} failed: {e(v)}</p>")
        pages = ["front", *[p.stem for p in _mids(t)], "hint", "hint_back", "back"]
        out.append("<div class=pages>" + "".join(
            f"<img title='{p}' src='{d}/{p}.jpg'>" for p in pages
            if (page_prep.out_dir(t) / f"{p}.jpg").exists()) + "</div>")
        out.append("<div class=boxes>")
        boxes, _ = store.to_boxes(rec)
        M.annotate(boxes)
        order = {b.box_id: b.box_order for b in boxes}
        for b in rec["boxes"]:
            cells = [c for row in b["cells"].split("/") for c in row.split(",")]
            conf = b.get("confidence") or [1] * 9
            grid = "".join(
                "<tr>" + "".join(
                    f"<td class={'lo' if conf[i] < 0.6 else ''}>"
                    f"{'' if cells[i] == '_' else e(cells[i])}</td>"
                    for i in range(r * 3, r * 3 + 3)) + "</tr>" for r in range(3))
            crop = page_prep.out_dir(t) / f"box_{b['box_id']:02d}.jpg"
            img = f"<img src='{d}/box_{b['box_id']:02d}.jpg'>" if crop.exists() and \
                b["box_id"] <= 12 else ""
            mid = f" · mid {b.get('filled_at_mid') or '–'}" if store.PERIOD == "6" else ""
            out.append(f"<div class=b><b>Box {b['box_id']}</b> · order "
                       f"{order.get(b['box_id']) or '–'} ({b['order_source']}) · sums "
                       f"{b['checked_sums']}{mid}{img}<table class=g>{grid}</table>"
                       f"<div class=n>{e(b.get('notes') or '')}</div></div>")
        out.append("</div>")
        if rec.get("page_notes"):
            out.append(f"<p class=n>Page notes: {e(rec['page_notes'])}</p>")
        boxes, _ = store.to_boxes(rec)
        m = M.student_measures(boxes)
        out.append("<p class=n>Measures: " + ", ".join(
            f"{k} = {'' if m[k] is None else round(m[k], 3)}" for k in codebook.MEASURE_COLUMNS)
            + "</p>")
        derived = store.derived(rec)
        for p in codebook.PERIOD_PASSES[store.PERIOD]:
            out.append(f"<h3>{p} pass</h3><table class=c>")
            for f in codebook.fields(store.PERIOD):
                if f["pass"] != p:
                    continue
                ev = rec.get("auto_evidence", {}).get(evidence_name(f) or "", "")
                out.append(f"<tr><td>{e(f['name'])}</td><td><b>"
                           f"{e(str(rec['codes'].get(f['name'], '')))}</b></td>"
                           f"<td>{e(ev)}</td></tr>")
            for k, kp in codebook.DERIVED_BY_PERIOD[store.PERIOD].items():
                if kp == p:
                    v = derived.get(k)
                    out.append(f"<tr><td>{k}</td><td><b>{'' if v is None else v}</b></td>"
                               f"<td>{e(codebook.DERIVED_TEXT[k])}</td></tr>")
            out.append("</table>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out))


# ---------------------------------------------------------------- self-consistency

def consistency(runs: dict[int, dict[str, dict]], path: Path) -> list[str]:
    """Compare repeat runs with run 1: cells and every code, per student."""
    import csv
    rows, summary = [], []
    base = runs[1]
    for rep, recs in runs.items():
        if rep == 1:
            continue
        same_cells = total_cells = same_codes = total_codes = 0
        for t, rec in recs.items():
            if t not in base:
                continue
            a = {b["box_id"]: b["cells"] for b in base[t]["boxes"]}
            for b in rec["boxes"]:
                ca = (a.get(b["box_id"]) or "_,_,_/_,_,_/_,_,_").replace("/", ",").split(",")
                cb = b["cells"].replace("/", ",").split(",")
                for i, (x, y) in enumerate(zip(ca, cb)):
                    total_cells += 1
                    same_cells += x == y
                    if x != y:
                        rows.append({"repeat": rep, "tracking": t, "item": f"box {b['box_id']} "
                                     f"c{i + 1}", "run1": x, f"run_n": y})
            for f in codebook.fields(store.PERIOD):
                if f["type"] == "text":
                    continue
                x, y = base[t]["codes"].get(f["name"], ""), rec["codes"].get(f["name"], "")
                total_codes += 1
                same_codes += x == y
                if x != y:
                    rows.append({"repeat": rep, "tracking": t, "item": f["name"], "run1": x,
                                 "run_n": y})
        summary.append(f"run {rep} vs run 1: cells {same_cells}/{total_cells} the same, "
                       f"codes {same_codes}/{total_codes} the same")
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["repeat", "tracking", "item", "run1", "run_n"])
        w.writeheader()
        w.writerows(rows)
    return summary


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Tool 2: automated coder")
    ap.add_argument("--students", help="comma-separated tracking numbers")
    ap.add_argument("--pilot", action="store_true", help="the pilot students in the config")
    ap.add_argument("--repeat", type=int, default=1,
                    help="run each student N times (runs 2+ are kept apart and compared "
                         "with run 1 for self-consistency)")
    ap.add_argument("--force", action="store_true", help="ignore the cache and call the API")
    ap.add_argument("--dry-run", action="store_true",
                    help="prepare pages and write the requests without calling the API")
    ap.add_argument("--workers", type=int, help="students coded in parallel")
    ap.add_argument("--period", default="5", help="class period: 5 (default) or 6")
    ap.add_argument("--boxes", choices=["human", "model"],
                    help="human: take the boxes from your finished coding (ground truth) and "
                         "only code; model: transcribe them first. Default from auto_config.json")
    ap.add_argument("--backend", choices=["claude_code", "api"],
                    help="claude_code (your Claude plan, no extra cost) or api "
                         "(ANTHROPIC_API_KEY, pay per use); default from auto_config.json")
    a = ap.parse_args(argv)
    use_period(a.period)
    cfg = load_config()
    if a.backend:
        cfg["backend"] = a.backend
    boxes = a.boxes or cfg.get("boxes", "human")

    known = [s["tracking"] for s in store.students()]
    ids = (cfg["pilot"] if a.pilot else a.students.split(",") if a.students else known)
    bad = [t for t in ids if t not in known]
    if bad:
        sys.exit(f"Unknown tracking numbers: {', '.join(bad)}")
    if boxes == "human":
        missing = [t for t in ids if human_boxes(t) is None]
        if missing and (a.students or a.pilot):
            sys.exit(f"No finished human worksheet pass for: {', '.join(missing)}. Code their "
                     f"boxes first, or use --boxes model.")
        if missing:
            print(f"Skipping (no finished human worksheet pass): {', '.join(missing)}")
            ids = [t for t in ids if t not in missing]

    if not a.dry_run:
        if cfg["backend"] == "api" and not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit("Set ANTHROPIC_API_KEY first (or use --backend claude_code / --dry-run).")
        if cfg["backend"] == "claude_code":
            try:
                print(f"Using Claude Code at {claude_binary(cfg)} (your Claude plan; "
                      f"ANTHROPIC_API_KEY is ignored)")
            except StopRun as e:
                sys.exit(str(e))

    print(f"Period {store.PERIOD}: model {cfg['model']}, prompt hash {prompt_hash(cfg)}, "
          f"{len(ids)} student(s) x {a.repeat} run(s), boxes from "
          f"{'your coding (no transcription)' if boxes == 'human' else 'the model'}")
    runs: dict[int, dict[str, dict]] = {}
    stopped: list[str] = []
    for rep in range(1, a.repeat + 1):
        def one(t):
            if stopped:
                return t, None
            try:
                rec = code_student(t, cfg, rep, a.force, a.dry_run, boxes)
            except StopRun as e:
                if not stopped:
                    stopped.append(str(e))
                log({"tracking": t, "stopped": str(e)})
                return t, None
            except Exception as e:  # noqa: BLE001  (show which student broke, keep going)
                log({"tracking": t, "crash": traceback.format_exc()})
                print(f"  {t}: FAILED ({e}); see auto_runs/log.jsonl")
                return t, None
            if a.dry_run:
                print(f"  {t}: pages prepared, requests written")
            else:
                errs = rec.get("auto_errors") or {}
                print(f"  {t}: run {rep} done" + (" (from cache)" if rec["all_cached"] else "")
                      + (f"  PROBLEMS: {errs}" if errs else ""))
            return t, rec
        with ThreadPoolExecutor(a.workers or cfg["workers"]) as pool:
            results = dict(pool.map(one, ids))
        runs[rep] = {t: r for t, r in results.items() if r is not None}
        if stopped:
            print(f"\nSTOPPED: {stopped[0]}\nFinished calls are cached; run the same "
                  f"command again (e.g. after the usage limit resets) to continue.")
        if a.dry_run:
            print(f"\nPages: {RUNS / 'pages'}\nRequests: {RUNS / 'dry_run'}")
            return
        if rep == 1:
            for rec in runs[1].values():
                store.save("auto", rec)
        if stopped:
            break
        else:
            d = RUNS / "repeat" / f"run{rep}"
            d.mkdir(parents=True, exist_ok=True)
            for t, rec in runs[rep].items():
                (d / f"{t}.json").write_text(json.dumps(rec, indent=1))

    box_csv, stu_csv = store.export("auto")
    review = store.DATA_DIR / "output" / "auto_review.html"
    review_page([runs[1][t] for t in ids if t in runs[1]], review)
    print(f"\nWrote {box_csv}\n      {stu_csv}\nReview page: {review}")
    if a.repeat > 1:
        path = store.DATA_DIR / "output" / "self_consistency.csv"
        for line in consistency(runs, path):
            print(line)
        print(f"Differences: {path}")


if __name__ == "__main__":
    main()
