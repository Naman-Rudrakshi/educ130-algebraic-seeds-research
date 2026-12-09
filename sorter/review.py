#!/usr/bin/env python3
"""Check and correct worksheet numbers in your browser, then re-sort.

    python3 sorter/review.py period_5_raw          # reviews period_5_raw_sorted/

Opens a page on this computer only (nothing is uploaded). For each worksheet the
sorter wasn't sure about, it shows the handwritten numbers up close plus the
whole front and back, with the guess already filled in:

    type the right numbers (or keep the guess), Enter = save and go to the next one
    Tab moves between the two boxes; B shows the back; arrow keys move when not typing

Answers are saved as you go to <sorted folder>/manual_overrides.csv, so you can
stop and pick up later. "Apply & re-sort" re-runs the sorter with your answers.
Use "Show all" to also spot-check the worksheets that were sorted automatically.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import tempfile
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sort_worksheets as sw  # noqa: E402

# Used when the report predates header positions: the top-left of an upright page.
DEFAULT_HEADER = (0.08, 0.06, 0.55, 0.22)


class Review:
    def __init__(self, raw: Path, out: Path) -> None:
        self.raw, self.out = raw, out
        self.overrides_path = out / "manual_overrides.csv"
        self.cache = HERE / ".build" / "review_cache" / raw.name
        self.cache.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.decisions: dict[str, tuple[int, int]] = {}  # front file -> (tracking, group)
        self.load()

    # ------------------------------------------------------------ state

    def load(self) -> None:
        report = self.out / "ocr_report.csv"
        if not report.exists():
            sys.exit(f"No {report}: run sort_worksheets.py on {self.raw} first.")
        rows = {r["file"]: r for r in csv.DictReader(open(report, newline=""))}
        self.rows = rows

        # A sheet is a front and the back paired with it (or a lone page).
        self.sheets, seen = [], set()
        for name, r in rows.items():
            if name in seen:
                continue
            partner = r.get("paired_with", "")
            if not partner and r["placed_as"] != "_needs_review":
                partner = self._partner_from_folder(name, r["placed_as"])
            pages = [name] + ([partner] if partner in rows and partner not in seen else [])
            if len(pages) == 2 and rows[pages[0]]["page"] == "back":
                pages.reverse()
            seen.update(pages)
            first = rows[pages[0]]
            self.sheets.append({
                "id": pages[0],
                "pages": [{"file": p, "kind": rows[p]["page"]} for p in pages],
                "guess_tracking": first["tracking"],
                "guess_group": first["group"],
                "placed_as": first["placed_as"],
                "needs_review": first["placed_as"] == "_needs_review",
                "problems": self._why(first),
            })
        self.sheets.sort(key=lambda s: sw.img_number(Path(s["id"])))
        by_file = {p["file"]: s["id"] for s in self.sheets for p in s["pages"]}

        # Earlier answers: this tool's file, then anything typed into review.csv.
        self.decisions = {}
        for path in (self.out / "_needs_review" / "review.csv", self.overrides_path):
            if path.exists():
                for f, (g, t) in sw.load_overrides(path).items():
                    if f in by_file:
                        self.decisions[by_file[f]] = (t, g)

    @staticmethod
    def _why(row: dict) -> str:
        """The sorter's reason for flagging a sheet, in plain words."""
        if row["placed_as"] != "_needs_review":
            return ""
        out = []
        for name in ("tracking", "group"):
            if row.get(f"{name}_sure") == "True":
                continue
            detail = row.get(f"{name}_detail", "")
            out.append(f"{name.capitalize()} number: "
                       + ("looks blank" if "model blank" in detail else "hard to read"))
        for p in row["problems"].split("; "):
            if "also read on" in p:
                others = [f for f in p.split("also read on ")[1].split(", ") if f != row["file"]]
                out.append(f"Same numbers as {', '.join(others)}: one of them is misread")
            elif p and not p.startswith(("tracking ", "group ", "vision ")):
                out.append(p[0].upper() + p[1:])
        return " · ".join(out) or row["problems"]

    def _partner_from_folder(self, name: str, placed_as: str) -> str:
        folder = self.out / placed_as
        if folder.is_dir():
            for f in folder.iterdir():
                other = f.name.split("_", 1)[-1]
                if other != name and other in self.rows:
                    return other
        return ""

    def state(self) -> dict:
        sheets = []
        for s in self.sheets:
            d = self.decisions.get(s["id"])
            sheets.append({**s, "decision": {"tracking": d[0], "group": d[1]} if d else None})
        return {"raw": str(self.raw), "out": str(self.out), "sheets": sheets,
                "max_tracking": sw.MAX_TRACKING, "max_group": sw.MAX_GROUP}

    def decide(self, sheet_id: str, tracking: int | None, group: int | None) -> None:
        with self.lock:
            if tracking is None:
                self.decisions.pop(sheet_id, None)
            else:
                self.decisions[sheet_id] = (tracking, group)
            self._write(self.overrides_path)

    def _write(self, path: Path) -> None:
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["file", "tracking", "group"])
            for f, (t, g) in sorted(self.decisions.items()):
                w.writerow([f, t, g])
        tmp.replace(path)

    def apply(self) -> dict:
        """Re-run the sorter with the answers so far."""
        with self.lock:
            with tempfile.TemporaryDirectory() as tmp:
                # The sorter replaces the output folder, so hand it a copy.
                ov = Path(tmp) / "overrides.csv"
                self._write(ov)
                r = subprocess.run(
                    [sys.executable, str(HERE / "sort_worksheets.py"), str(self.raw),
                     "-o", str(self.out), "--force", "--overrides", str(ov)],
                    capture_output=True, text=True)
                if not self.overrides_path.exists() and self.out.exists():
                    self._write(self.overrides_path)  # never lose answers on a failed run
            self.load()
        summary = [l.split(":")[0] for l in r.stdout.splitlines()
                   if l.startswith("Sorted") or "need a look" in l]
        return {"ok": r.returncode == 0, "summary": summary,
                "error": "" if r.returncode == 0 else r.stderr[-2000:]}

    # ------------------------------------------------------------ images

    def image(self, kind: str, name: str) -> Path | None:
        """Upright JPEG of a page (kind=page) or of its number blanks (kind=header)."""
        row = self.rows.get(name)
        src = self.raw / name
        if row is None or kind not in ("page", "header") or not src.exists():
            return None
        dest = self.cache / f"{kind}_{name}.jpg"
        if dest.exists() and dest.stat().st_mtime >= src.stat().st_mtime:
            return dest
        rot = row.get("rotation") or "0"
        if kind == "header":
            rect = [float(v) for v in row["header"].split()] if row.get("header") else DEFAULT_HEADER
            size = 1600
        else:
            rect, size = (0, 0, 1, 1), 1800
        res = sw.run_ocr("save", str(src), rot, str(dest), *(str(v) for v in rect), str(size))
        return dest if "error" not in res and dest.exists() else None

    def warm_cache(self) -> None:
        """Make the images ahead of time, in review order, so pages flip instantly."""
        order = sorted(self.sheets, key=lambda s: not s["needs_review"])
        jobs = [(k, p["file"]) for s in order for p in s["pages"]
                for k in (("header", "page") if p is s["pages"][0] else ("page",))]
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda j: self.image(*j), jobs))


def make_handler(review: Review):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/":
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")
            elif path == "/api/state":
                self._json(review.state())
            elif path.startswith("/img/"):
                _, _, kind, name = path.split("/", 3)
                img = review.image(kind, unquote(name))
                if img:
                    self._send(200, img.read_bytes(), "image/jpeg")
                else:
                    self._send(404, b"not found", "text/plain")
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            path = urlparse(self.path).path
            if path == "/api/decide":
                ids = {s["id"] for s in review.sheets}
                if body.get("id") not in ids:
                    return self._json({"error": "unknown sheet"}, 400)
                if body.get("clear"):
                    review.decide(body["id"], None, None)
                else:
                    try:
                        t, g = int(body["tracking"]), int(body["group"])
                    except (KeyError, TypeError, ValueError):
                        return self._json({"error": "tracking and group must be numbers"}, 400)
                    review.decide(body["id"], t, g)
                self._json({"ok": True})
            elif path == "/api/apply":
                self._json(review.apply())
            else:
                self._send(404, b"not found", "text/plain")

    return Handler


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Worksheet review</title>
<style>
  :root { --bg:#f6f5f2; --panel:#fff; --ink:#1d1d1f; --muted:#6b6b70; --line:#e3e1dc;
          --accent:#2f6fde; --ok:#1f8a4c; --warn:#b4541a; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
         color:var(--ink); background:var(--bg); display:grid;
         grid-template-columns: 240px 1fr 340px; height:100vh; }
  #list { overflow:auto; border-right:1px solid var(--line); background:var(--panel); }
  #list header { padding:14px 14px 8px; position:sticky; top:0; background:var(--panel);
                 border-bottom:1px solid var(--line); }
  #list h1 { font-size:15px; margin:0 0 6px; }
  #progress { color:var(--muted); font-size:13px; }
  #list label { font-size:13px; color:var(--muted); display:flex; gap:6px; margin-top:6px; }
  .item { padding:8px 14px; cursor:pointer; display:flex; justify-content:space-between;
          gap:8px; font-size:13px; border-bottom:1px solid #f0eee9; }
  .item:hover { background:#f3f6fd; }
  .item.cur { background:#e6eefc; }
  .item .st { font-size:12px; white-space:nowrap; }
  .st.done { color:var(--ok); } .st.todo { color:var(--warn); } .st.auto { color:var(--muted); }
  #view { overflow:auto; padding:18px; display:flex; flex-direction:column; gap:14px; }
  #header img { max-width:100%; max-height:200px; border-radius:6px; border:1px solid var(--line);
                display:block; background:#ddd; min-height:120px; }
  #tabs { display:flex; gap:6px; }
  #tabs button { border:1px solid var(--line); background:var(--panel); padding:5px 12px;
                 border-radius:6px; cursor:pointer; font:inherit; font-size:13px; }
  #tabs button.on { background:var(--ink); color:#fff; border-color:var(--ink); }
  #pageimg { max-width:100%; max-height:calc(100vh - 310px); object-fit:contain;
             align-self:flex-start; border-radius:6px; border:1px solid var(--line); cursor:zoom-in; }
  #pageimg.zoom { max-height:none; cursor:zoom-out; }
  #form { background:var(--panel); border-left:1px solid var(--line); padding:20px;
          display:flex; flex-direction:column; gap:14px; overflow:auto; }
  #form h2 { margin:0; font-size:16px; }
  #files { color:var(--muted); font-size:13px; }
  .field label { display:block; font-size:13px; color:var(--muted); margin-bottom:4px; }
  .field input { width:100%; font-size:28px; padding:8px 12px; border:1px solid #cfccc5;
                 border-radius:8px; font-variant-numeric: tabular-nums; }
  .field input:focus { outline:2px solid var(--accent); border-color:transparent; }
  .guess { font-size:12px; color:var(--muted); margin-top:3px; }
  #why { font-size:13px; color:var(--warn); background:#fbf3ec; border-radius:6px; padding:8px 10px; }
  #why:empty { display:none; }
  #warn { font-size:13px; color:#a12; } #warn:empty { display:none; }
  .btns { display:flex; gap:8px; flex-wrap:wrap; }
  .btns button, #apply { font:inherit; padding:9px 14px; border-radius:8px; cursor:pointer;
                         border:1px solid #cfccc5; background:var(--panel); }
  button.primary { background:var(--accent); color:#fff; border-color:var(--accent); }
  #apply { margin-top:auto; background:var(--ok); color:#fff; border-color:var(--ok); }
  #apply:disabled { opacity:.6; cursor:wait; }
  #result { font-size:13px; white-space:pre-wrap; color:var(--muted); }
  kbd { font:12px ui-monospace, monospace; background:#eee; border-radius:4px; padding:1px 5px; }
  .keys { font-size:12px; color:var(--muted); line-height:1.8; }
</style></head>
<body>
<div id="list"><header><h1>Worksheets</h1><div id="progress"></div>
  <label><input type="checkbox" id="showall"> Show all (incl. auto-sorted)</label></header>
  <div id="items"></div></div>
<div id="view">
  <div id="header"><img id="headimg" alt="number blanks"></div>
  <div id="tabs"></div>
  <img id="pageimg" alt="page">
</div>
<div id="form">
  <div><h2 id="title"></h2><div id="files"></div></div>
  <div id="why"></div>
  <div class="field"><label for="t">Tracking number</label>
    <input id="t" inputmode="numeric" autocomplete="off"><div class="guess" id="tg"></div></div>
  <div class="field"><label for="g">Group number</label>
    <input id="g" inputmode="numeric" autocomplete="off"><div class="guess" id="gg"></div></div>
  <div id="warn"></div>
  <div class="btns">
    <button class="primary" id="save">Save &amp; next</button>
    <button id="skip">Skip</button>
    <button id="clear">Clear answer</button>
  </div>
  <div class="keys"><kbd>Enter</kbd> save &amp; next · <kbd>Tab</kbd> next box ·
    <kbd>Esc</kbd> stop typing<br><kbd>←</kbd>/<kbd>→</kbd> previous/next · <kbd>B</kbd> front/back ·
    <kbd>Z</kbd> zoom page</div>
  <button id="apply">Apply &amp; re-sort</button>
  <div id="result"></div>
</div>
<script>
let S = null, cur = 0, side = 0;
const $ = id => document.getElementById(id);
const img = (k, f) => `/img/${k}/${encodeURIComponent(f)}`;

function visible() {
  return S.sheets.filter(s => $('showall').checked || s.needs_review || s.decision);
}
function status(s) {
  if (s.decision) return ['done', `✓ #${s.decision.tracking} / g${s.decision.group}`];
  if (s.needs_review) return ['todo', 'to check'];
  return ['auto', s.placed_as.replace('Group_', 'g').replace('/Student_', ' #')];
}
async function load(keepId) {
  S = await (await fetch('/api/state')).json();
  const v = visible();
  let i = keepId ? v.findIndex(s => s.id === keepId) : -1;
  if (i < 0) i = v.findIndex(s => s.needs_review && !s.decision);
  cur = Math.max(0, i);
  render();
}
function renderList() {
  const v = visible();
  const todo = S.sheets.filter(s => s.needs_review && !s.decision).length;
  const checked = S.sheets.filter(s => s.decision).length;
  $('progress').textContent = `${todo} left to check · ${checked} answered`;
  $('items').innerHTML = '';
  v.forEach((s, i) => {
    const [cls, txt] = status(s);
    const d = document.createElement('div');
    d.className = 'item' + (i === cur ? ' cur' : '');
    d.innerHTML = `<span>${s.id.replace(/\.heic$/i, '')}</span><span class="st ${cls}">${txt}</span>`;
    d.onclick = () => { cur = i; side = 0; render(); };
    $('items').appendChild(d);
    if (i === cur) d.scrollIntoView({block: 'nearest'});
  });
}
function render() {
  renderList();
  const v = visible(), s = v[cur];
  if (!s) { $('title').textContent = 'Nothing to check 🎉'; return; }
  $('title').textContent = `Worksheet ${cur + 1} of ${v.length}`;
  $('files').textContent = s.pages.map(p => `${p.kind}: ${p.file}`).join(' · ');
  $('why').textContent = s.needs_review ? s.problems : '';
  $('headimg').src = img('header', s.pages[0].file);
  $('tabs').innerHTML = '';
  s.pages.forEach((p, i) => {
    const b = document.createElement('button');
    b.textContent = p.kind === 'unknown' ? `page ${i + 1}` : p.kind;
    b.className = i === side ? 'on' : '';
    b.onclick = () => { side = i; render(); };
    $('tabs').appendChild(b);
  });
  side = Math.min(side, s.pages.length - 1);
  $('pageimg').src = img('page', s.pages[side].file);
  $('pageimg').classList.remove('zoom');
  const d = s.decision;
  $('t').value = d ? d.tracking : s.guess_tracking;
  $('g').value = d ? d.group : s.guess_group;
  $('tg').textContent = `scanner read: ${s.guess_tracking || 'nothing'}`;
  $('gg').textContent = `scanner read: ${s.guess_group || 'nothing'}`;
  checkDupe();
  $('t').focus(); $('t').select();
  // Preload the next sheet's pictures.
  const n = v[cur + 1];
  if (n) n.pages.forEach((p, i) => { new Image().src = img('page', p.file);
                                     if (!i) new Image().src = img('header', p.file); });
}
function claimOf(s) {
  if (s.decision) return [s.decision.tracking, s.decision.group];
  const m = !s.needs_review && s.placed_as.match(/Group_(\d+)\/Student_(\d+)/);
  return m ? [+m[2], +m[1]] : null;
}
function checkDupe() {
  const s = visible()[cur], t = +$('t').value, g = +$('g').value;
  const other = S.sheets.find(o => o !== s && (c => c && c[0] === t && c[1] === g)(claimOf(o)));
  $('warn').textContent = other && t && g
    ? `Heads up: ${other.id} is already group ${g} / #${t}. Saving both sends the other one back to review unless you answered it too.`
    : '';
}
async function save(advance = true) {
  const s = visible()[cur], t = $('t').value.trim(), g = $('g').value.trim();
  if (!/^\d+$/.test(t) || !/^\d+$/.test(g) || +t < 1 || +g < 1 || +t > S.max_tracking || +g > S.max_group) {
    $('warn').textContent = `Enter a tracking number (1–${S.max_tracking}) and group (1–${S.max_group}). Use Skip if you can't tell.`;
    return;
  }
  await fetch('/api/decide', {method: 'POST', body: JSON.stringify({id: s.id, tracking: +t, group: +g})});
  s.decision = {tracking: +t, group: +g};
  if (advance) next(); else render();
}
function next() {
  const v = visible();
  // Jump to the next one still unchecked; otherwise just the next one.
  let i = v.findIndex((s, j) => j > cur && s.needs_review && !s.decision);
  cur = i >= 0 ? i : Math.min(cur + 1, v.length - 1); side = 0; render();
}
function prev() { cur = Math.max(0, cur - 1); side = 0; render(); }

$('save').onclick = () => save();
$('skip').onclick = () => { cur = Math.min(cur + 1, visible().length - 1); side = 0; render(); };
$('clear').onclick = async () => {
  const s = visible()[cur];
  await fetch('/api/decide', {method: 'POST', body: JSON.stringify({id: s.id, clear: true})});
  s.decision = null; render();
};
$('showall').onchange = () => { const id = visible()[cur]?.id; load(id); };
$('t').oninput = $('g').oninput = checkDupe;
$('pageimg').onclick = () => $('pageimg').classList.toggle('zoom');
$('apply').onclick = async () => {
  const id = visible()[cur]?.id;
  $('apply').disabled = true; $('result').textContent = 'Re-sorting… (about 20 seconds)';
  const r = await (await fetch('/api/apply', {method: 'POST'})).json();
  $('apply').disabled = false;
  $('result').textContent = r.ok ? r.summary.join('\n') : 'Re-sort failed:\n' + r.error;
  await load(id);
};
document.addEventListener('keydown', e => {
  const typing = ['t', 'g'].includes(document.activeElement.id);
  if (e.key === 'Enter') { e.preventDefault(); save(); return; }
  if (e.key === 'Escape') { document.activeElement.blur(); return; }
  if (typing) return;
  if (e.key === 'ArrowRight') next();
  else if (e.key === 'ArrowLeft') prev();
  else if (e.key.toLowerCase() === 'b') { const s = visible()[cur]; side = (side + 1) % s.pages.length; render(); $('t').blur(); }
  else if (e.key.toLowerCase() === 'z') $('pageimg').classList.toggle('zoom');
  else if (/^\d$/.test(e.key)) { $('t').focus(); }
});
load();
</script></body></html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path, help="folder of raw worksheet photos (same as for the sorter)")
    ap.add_argument("-o", "--output", type=Path, help="sorted folder (default: <input>_sorted)")
    ap.add_argument("--port", type=int, default=0, help="port to serve on (default: any free one)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser automatically")
    a = ap.parse_args()

    raw = a.input.resolve()
    out = (a.output or raw.with_name(raw.name + "_sorted")).resolve()
    if not raw.is_dir():
        sys.exit(f"{raw} is not a folder")
    review = Review(raw, out)
    threading.Thread(target=review.warm_cache, daemon=True).start()

    server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(review))
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    todo = sum(1 for s in review.sheets if s.get("needs_review") and s["id"] not in review.decisions)
    print(f"Reviewing {out}  ({todo} worksheets to check)")
    print(f"Open {url}  — press Ctrl+C here when you're done.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. Answers are saved in", review.overrides_path)


if __name__ == "__main__":
    main()
