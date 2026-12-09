#!/usr/bin/env python3
"""Tool 1: the manual coding app.

    python3 coding/manual_app.py              # period 5: http://127.0.0.1:5005
    python3 coding/manual_app.py --period 6   # period 6: http://127.0.0.1:5006

Runs on this computer only. Every change is saved as you type, to
<data dir>/human/<tracking>.json (coding_data/ for period 5, coding_data_p6/ for
period 6); "Export CSVs" writes boxes_human.csv and students_human.csv to
<data dir>/output/.
"""
from __future__ import annotations

import argparse
import sys
import webbrowser
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file

sys.path.insert(0, str(Path(__file__).resolve().parent))
import codebook  # noqa: E402
import store  # noqa: E402

CODER = "human"
app = Flask(__name__, static_folder="static", static_url_path="/static")


@app.get("/")
def index():
    return send_file(Path(app.static_folder) / "manual.html")


@app.get("/api/codebook")
def api_codebook():
    return jsonify(codebook.as_json(store.PERIOD))


@app.get("/api/students")
def api_students():
    out = []
    for s in store.students():
        rec = store.load(CODER, s["tracking"])
        out.append({k: v for k, v in s.items() if k != "pages"} | {"status": rec["status"]})
    return jsonify(out)


@app.get("/api/record/<tracking>")
def api_get(tracking):
    try:
        rec = store.load(CODER, tracking)
    except (KeyError, ValueError):
        abort(404)
    s = store.student(tracking)
    computed = store.compute(CODER, rec)[tracking]
    return jsonify({"record": rec, "student": s, **computed})


@app.put("/api/record/<tracking>")
def api_put(tracking):
    rec = request.get_json(force=True)
    if rec.get("tracking") != tracking or store.student(tracking) is None:
        abort(400)
    rec["codebook_version"] = codebook.CODEBOOK_VERSION
    saved = store.save(CODER, rec)
    computed = store.compute(CODER)[tracking]
    return jsonify({"updated": saved["updated"], **computed})


@app.post("/api/export")
def api_export():
    boxes, students = store.export(CODER)
    return jsonify({"boxes": str(boxes), "students": str(students)})


@app.post("/api/turn")
def api_turn():
    try:
        rot = store.turn_page(request.get_json(force=True)["file"])
    except KeyError:
        abort(404)
    return jsonify({"rotation": rot})


@app.get("/img/<path:filename>")
def img(filename):
    p = store.page_image(filename)
    if p is None:
        abort(404)
    return send_file(p, mimetype="image/jpeg", max_age=3600)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--period", default="5", help="class period: 5 (default) or 6")
    ap.add_argument("--port", type=int, help="default 5005 for period 5, 5006 for period 6")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    store.use_period(a.period)
    port = a.port or 5000 + int(a.period)
    url = f"http://127.0.0.1:{port}/"
    print(f"Coding app, period {store.PERIOD}: {url}  (Ctrl+C to stop; your work is saved "
          f"as you go to {store.DATA_DIR / CODER})")
    if not a.no_browser:
        webbrowser.open(url)
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
