#!/usr/bin/env python3
"""Check and fix which student each period 6 photo belongs to, in your browser.

    python3 sorter/review_period6.py

Opens a page on this computer only (nothing is uploaded). It edits
sorter/period6_pages.csv, one row per photo, and starts with the photos whose
assignment was a guess (confidence review / low / medium). For each one you see the
photo, the photos taken just before and after it with their assignments, and a form:

    tracking   e.g. 18, or 12_A / 12_B for the two students who both wrote 12
               (leave blank to keep the photo in period_6_needs_review/)
    group      filled in for you from the student's other photos; blank = no group
    page       front / reflection / hint / hint_back

Enter = save and go to the next one. Arrow keys move when you're not typing, R rotates
the photo. Saved rows get confidence "checked". "Apply" rebuilds the sorted/ folders
with make_folders.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import sort_worksheets as sw  # noqa: E402

CSV = HERE / "period6_pages.csv"
RAW = ROOT / "period_6_raw"
SETS = {"mid_period": "first_checkpoint", "end_of_period": "end_of_per"}
CACHE = HERE / ".cache_period6"
PAGES = ["front", "reflection", "hint", "hint_back"]
COLS = ["set", "file", "tracking", "group", "page", "confidence", "note"]


class Mapping:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        with open(CSV, newline="") as fh:
            self.rows = list(csv.DictReader(fh))
        CACHE.mkdir(exist_ok=True)

    def key(self, r: dict) -> str:
        return f"{r['set']}/{r['file']}"

    def state(self) -> dict:
        return {"rows": self.rows, "pages": PAGES}

    def save(self, key: str, tracking: str, group: str, page: str, note: str | None) -> dict:
        tracking, group = tracking.strip(), group.strip()
        if page not in PAGES:
            raise ValueError(f"page must be one of {PAGES}")
        if group and not group.isdigit():
            raise ValueError("group must be a number or blank")
        with self.lock:
            row = next(r for r in self.rows if self.key(r) == key)
            row.update(tracking=tracking, group=group, page=page,
                       confidence="checked" if tracking else "review")
            if note is not None:
                row["note"] = note
            tmp = CSV.with_suffix(".tmp")
            with open(tmp, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=COLS)
                w.writeheader()
                w.writerows(self.rows)
            tmp.replace(CSV)
            return row

    def image(self, key: str) -> Path | None:
        row = next((r for r in self.rows if self.key(r) == key), None)
        if row is None:
            return None
        src = RAW / SETS[row["set"]] / row["file"]
        dest = CACHE / f"{row['set']}__{row['file']}.jpg"
        if dest.exists():
            return dest
        if not src.exists():
            return None
        info = sw.run_ocr("page", str(src))
        rot = str(info.get("rotation", 0)) if "error" not in info else "0"
        res = sw.run_ocr("save", str(src), rot, str(dest), "0", "0", "1", "1", "1800")
        return dest if "error" not in res and dest.exists() else None

    def warm(self) -> None:
        order = sorted(self.rows, key=lambda r: r["confidence"] == "high")
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda r: self.image(self.key(r)), order))


def seed_cache(scratch: Path | None) -> None:
    """Reuse upright renders made earlier, if they are still around."""
    if not scratch or not scratch.is_dir():
        return
    names = {"mid_period": "first_checkpoint", "end_of_period": "end_of_per"}
    for set_, folder in names.items():
        for f in (RAW / folder).iterdir():
            dest = CACHE / f"{set_}__{f.name}.jpg"
            for cand in (scratch / f"{folder}__{f.name}.jpg", scratch / f"{folder}__{f.name}"):
                if cand.exists() and not dest.exists() and cand.suffix.lower() == ".jpg":
                    dest.write_bytes(cand.read_bytes())
                    break


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>Period 6 photos</title>
<style>
body{font:14px system-ui,sans-serif;margin:0;display:flex;height:100vh;background:#f4f4f2;color:#222}
#side{width:290px;overflow:auto;border-right:1px solid #ccc;background:#fff}
#side div{padding:4px 8px;cursor:pointer;border-bottom:1px solid #eee;font-size:12px}
#side div.cur{background:#dde8ff}
.badge{display:inline-block;min-width:50px;font-weight:600}
.c-review{color:#c00}.c-low{color:#d60}.c-medium{color:#a80}.c-checked{color:#080}.c-high{color:#888}
#main{flex:1;display:flex;flex-direction:column;overflow:hidden}
#bar{padding:8px 12px;background:#fff;border-bottom:1px solid #ccc;display:flex;gap:12px;align-items:center;flex-wrap:wrap}
#bar input,#bar select{font-size:16px;padding:3px 6px}
#trk{width:80px}#grp{width:50px}#note{width:360px;font-size:13px!important}
#view{flex:1;display:flex;gap:10px;padding:10px;overflow:hidden}
#big{flex:1;display:flex;align-items:center;justify-content:center;overflow:auto}
#big img{max-width:100%;max-height:100%;transition:transform .2s}
#nb{width:250px;overflow:auto;display:flex;flex-direction:column;gap:6px}
.n{background:#fff;border:2px solid #ddd;padding:3px;cursor:pointer;font-size:12px}
.n.cur{border-color:#36f}.n img{width:100%;display:block}
button{font-size:14px;padding:5px 12px;cursor:pointer}
#msg{color:#080;font-weight:600}
</style></head><body>
<div id="side"></div>
<div id="main">
 <div id="bar">
  <b id="name"></b>
  <label>tracking <input id="trk"></label>
  <label>group <input id="grp"></label>
  <label>page <select id="pg"></select></label>
  <button id="save">Save &amp; next (Enter)</button>
  <label><input type="checkbox" id="all"> show all photos</label>
  <button id="apply">Apply → rebuild folders</button>
  <span id="msg"></span>
  <div style="width:100%"><small>note</small> <input id="note"> <span id="why" style="color:#666"></span></div>
 </div>
 <div id="view"><div id="big"><img id="img"></div><div id="nb"></div></div>
</div>
<script>
let S, list = [], i = 0, rot = 0;
const $ = id => document.getElementById(id);
const K = r => r.set + "/" + r.file;
const label = r => (r.tracking || "?") + (r.group ? " g" + r.group : "") + " " + r.page;
async function load() {
  S = await (await fetch("/api/state")).json();
  $("pg").innerHTML = S.pages.map(p => `<option>${p}</option>`).join("");
  build(); show();
}
function build() {
  const cur = list[i] && K(list[i]);
  list = S.rows.filter(r => $("all").checked || r.confidence !== "high");
  i = Math.max(0, list.findIndex(r => K(r) === cur));
  $("side").innerHTML = list.map((r, j) =>
    `<div data-j="${j}"><span class="badge c-${r.confidence}">${r.confidence}</span> ${r.set === "mid_period" ? "mid" : "end"} ${r.file.replace(/\.\w+$/, "")} → <b>${label(r)}</b></div>`).join("");
  $("side").querySelectorAll("div").forEach(d => d.onclick = () => { i = +d.dataset.j; show(); });
}
function show() {
  const r = list[i]; if (!r) return;
  rot = 0; $("img").style.transform = "";
  $("side").querySelectorAll("div").forEach((d, j) => d.classList.toggle("cur", j === i));
  $("side").children[i].scrollIntoView({block: "nearest"});
  $("name").textContent = `${i + 1}/${list.length}  ${r.set} ${r.file}`;
  $("trk").value = r.tracking; $("grp").value = r.group; $("pg").value = r.page;
  $("note").value = r.note; $("why").textContent = "was: " + r.confidence;
  $("img").src = "/img/" + encodeURIComponent(K(r));
  const all = S.rows.filter(x => x.set === r.set), k = all.indexOf(r);
  $("nb").innerHTML = all.slice(Math.max(0, k - 3), k + 4).map(x =>
    `<div class="n ${x === r ? "cur" : ""}" data-k="${K(x)}"><b>${label(x)}</b> <span class="c-${x.confidence}">${x.confidence}</span><br>${x.file}<img loading="lazy" src="/img/${encodeURIComponent(K(x))}"></div>`).join("");
  $("nb").querySelectorAll(".n").forEach(d => d.onclick = () => {
    let j = list.findIndex(x => K(x) === d.dataset.k);
    if (j < 0) { $("all").checked = true; build(); j = list.findIndex(x => K(x) === d.dataset.k); }
    i = j; show();
  });
  $("trk").focus(); $("trk").select();
}
$("trk").onchange = () => {   // fill the group from this student's other photos
  const t = $("trk").value.trim(), o = S.rows.find(x => x.tracking === t && x !== list[i]);
  if (o) $("grp").value = o.group;
};
async function save() {
  const r = list[i];
  $("trk").onchange();
  const res = await fetch("/api/save", {method: "POST", body: JSON.stringify({key: K(r),
    tracking: $("trk").value, group: $("grp").value, page: $("pg").value, note: $("note").value})});
  const j = await res.json();
  if (!res.ok) { alert(j.error); return; }
  Object.assign(r, j.row); build();
  $("msg").textContent = "saved " + r.file;
  if (i < list.length - 1) i++; show();
}
$("save").onclick = save;
$("all").onchange = () => { build(); show(); };
$("apply").onclick = async () => {
  $("msg").textContent = "rebuilding folders…";
  const j = await (await fetch("/api/apply", {method: "POST"})).json();
  $("msg").textContent = j.output;
};
document.onkeydown = e => {
  const typing = ["INPUT", "SELECT"].includes(document.activeElement.tagName);
  if (e.key === "Enter") { e.preventDefault(); save(); }
  else if (!typing && e.key === "ArrowDown" || e.key === "ArrowRight" && !typing) { i = Math.min(list.length - 1, i + 1); show(); }
  else if (!typing && (e.key === "ArrowUp" || e.key === "ArrowLeft")) { i = Math.max(0, i - 1); show(); }
  else if (!typing && e.key.toLowerCase() === "r") { rot += 90; $("img").style.transform = `rotate(${rot}deg)`; }
  else if (e.key === "Escape") document.activeElement.blur();
};
load();
</script></body></html>"""


def make_handler(m: Mapping):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store" if "json" in ctype else "max-age=3600")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            path = unquote(urlparse(self.path).path)
            if path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._json(m.state())
            elif path.startswith("/img/"):
                p = m.image(path[5:])
                if p:
                    self._send(200, p.read_bytes(), "image/jpeg")
                else:
                    self._send(404, b"no image", "text/plain")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            path = urlparse(self.path).path
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            try:
                if path == "/api/save":
                    row = m.save(body["key"], body.get("tracking", ""), body.get("group", ""),
                                 body.get("page", ""), body.get("note"))
                    self._json({"row": row})
                elif path == "/api/apply":
                    r = subprocess.run([sys.executable, str(HERE / "make_folders.py")],
                                       capture_output=True, text=True)
                    self._json({"output": (r.stdout + r.stderr).strip().replace("\n", " · ")})
                else:
                    self._json({"error": "not found"}, 404)
            except (ValueError, StopIteration, KeyError) as e:
                self._json({"error": str(e) or "unknown photo"}, 400)

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--seed", help="folder of upright renders to reuse")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    m = Mapping()
    seed_cache(Path(a.seed) if a.seed else None)
    threading.Thread(target=m.warm, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(m))
    url = f"http://127.0.0.1:{a.port}/"
    print(f"Reviewing {CSV} at {url}  (Ctrl+C to stop)")
    if not a.no_browser:
        webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
