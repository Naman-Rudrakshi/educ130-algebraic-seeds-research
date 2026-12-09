// Manual coding app. All formulas live in measures.py on the server; this page only
// edits the record, autosaves it, and shows what the server computes.
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

let CB = null, STUDENTS = [], cur = null, rec = null, computed = null;
let pass = 'worksheet', PERIOD = '5';
const LABELS = {worksheet: 'Worksheet pass', warmup: 'Warm-up pass', hint: 'Hint pass'};
let page = 0, saveTimer = null, saving = Promise.resolve();

// ------------------------------------------------------------------ boot
async function boot() {
  CB = await (await fetch('/api/codebook')).json();
  PERIOD = CB.period || '5';
  CB.pass_labels = CB.pass_labels || LABELS;
  $('#cbver').textContent = `period ${PERIOD} · codebook v${CB.version}`;
  document.title = `Magic squares coding · period ${PERIOD}`;
  const saved = localStorage.getItem(lsKey('pass'));
  pass = CB.passes.includes(saved) ? saved : CB.passes[0];
  $('#passes').innerHTML = CB.passes.map(p => `<button data-pass="${p}">${esc(CB.pass_labels[p] || p)}</button>`).join('');
  $('#qpasses').textContent = CB.passes.map(p => p[0].toUpperCase()).join(' · ');
  $('#qpasses').title = CB.passes.map(p => CB.pass_labels[p] || p).join(' / ');
  $$('#passes button').forEach(b => b.onclick = async () => {
    await flush();
    pass = b.dataset.pass; localStorage.setItem(lsKey('pass'), pass); page = 0; view = {}; renderAll();
  });
  await loadQueue();
  const q = new URLSearchParams(location.search);
  if (q.get('pass') && CB.passes.includes(q.get('pass'))) pass = q.get('pass');
  const last = q.get('student') || localStorage.getItem(lsKey('student'));
  await open(STUDENTS.some(s => s.tracking === last) ? last : STUDENTS[0].tracking);
}

async function loadQueue() {
  STUDENTS = await (await fetch('/api/students')).json();
  renderQueue();
}

const DOT = {not_started: '○', in_progress: '◐', done: '●'};
function renderQueue() {
  $('#qlist').innerHTML = STUDENTS.map(s => `
    <div class="qitem ${s.tracking === cur ? 'cur' : ''}" data-t="${esc(s.tracking)}"
         title="${esc(s.front_file)}${s.note ? ' — ' + esc(s.note) : ''}">
      <span>${esc(s.tracking)}${s.id_status === 'needs_check' ? ' <span class="chk">?</span>' : ''}</span>
      <span>${esc(s.group) || '–'}</span>
      <span class="st">${CB.passes.map(p => DOT[s.status[p] || 'not_started'] || '○').join('')}</span>
    </div>`).join('');
  $$('.qitem').forEach(el => el.onclick = () => open(el.dataset.t));
  const c = $('.qitem.cur'); if (c) c.scrollIntoView({block: 'nearest'});
}

// ------------------------------------------------------------------ open / save
async function open(tracking) {
  await flush();
  const r = await (await fetch(`/api/record/${encodeURIComponent(tracking)}`)).json();
  cur = tracking; rec = r.record; computed = r;
  // A copy kept in this browser survives a refresh even if the last save never arrived.
  const local = JSON.parse(localStorage.getItem(pendingKey(tracking)) || 'null');
  if (local && (!rec.updated || local._edited > Date.parse(rec.updated))) {
    rec = local; toast('Restored unsaved changes from this browser'); scheduleSave(0);
  }
  localStorage.setItem(lsKey('student'), tracking);
  page = 0; view = {};
  renderAll();
}

// Period 5 keeps the key it always had, so changes saved in this browser are still found.
const lsKey = k => PERIOD === '5' ? k : `p${PERIOD}:${k}`;
const pendingKey = t => lsKey('pending:' + t);

function changed() {
  if (rec.status[pass] === 'not_started') rec.status[pass] = 'in_progress';
  rec._edited = Date.now();
  localStorage.setItem(pendingKey(rec.tracking), JSON.stringify(rec));
  scheduleSave();
}

function scheduleSave(delay = 350) {
  clearTimeout(saveTimer);
  $('#saved').textContent = 'Saving…'; $('#saved').classList.remove('err');
  saveTimer = setTimeout(() => { saving = saving.then(doSave); }, delay);
}

async function doSave() {
  const body = {...rec}; delete body._edited; delete body.group;
  const t = rec.tracking;
  try {
    const r = await fetch(`/api/record/${encodeURIComponent(t)}`, {
      method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    if (!r.ok) throw new Error(r.status);
    const res = await r.json();
    if (rec && rec.tracking === t) {
      rec.updated = res.updated; computed = res; renderComputed();
    }
    localStorage.removeItem(pendingKey(t));
    $('#saved').textContent = 'Saved ' + new Date(res.updated).toLocaleTimeString();
    const s = STUDENTS.find(s => s.tracking === t);
    if (s) { s.status = {...body.status}; renderQueue(); }
  } catch (e) {
    $('#saved').textContent = 'Not saved — is the app still running? (kept in this browser)';
    $('#saved').classList.add('err');
  }
}

async function flush() {
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; if (rec) saving = saving.then(doSave); }
  await saving;
}
window.addEventListener('beforeunload', () => {
  if (rec && saveTimer) {
    const body = {...rec}; delete body._edited; delete body.group;
    fetch(`/api/record/${encodeURIComponent(rec.tracking)}`, {method: 'PUT', keepalive: true,
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  }
});

// ------------------------------------------------------------------ render
function renderAll() {
  const s = STUDENTS.find(s => s.tracking === cur);
  $('#who').innerHTML = `#${esc(cur)} <span class="g">· group ${esc(s.group) || '(none)'}</span>`;
  $('#who').title = s.note || '';
  $$('#passes button').forEach(b => b.classList.toggle('on', b.dataset.pass === pass));
  $('#ws-only').classList.toggle('hidden', pass !== 'worksheet');
  renderDone();
  renderPages();
  if (pass === 'worksheet') renderBoxes();
  renderCodes();
  renderComputed();
  renderQueue();
}

function renderDone() {
  const d = rec.status[pass] === 'done';
  $('#done').textContent = d ? '✓ Done (click to reopen)' : 'Mark done';
  $('#done').classList.toggle('is-done', d);
}

function pages() {
  const s = STUDENTS.find(s => s.tracking === cur);
  // The server says which photos each pass shows. Period 5: worksheet pass = the front
  // only (rule 7), warm-up pass = both pages.
  if (s.pages_by_pass) return s.pages_by_pass[pass] || [];
  const p = [{label: 'Front (worksheet)', file: s.front_file}];
  if (pass === 'warmup' && s.back_file) p.push({label: 'Back (warm-up area)', file: s.back_file});
  return p;
}

function renderPages() {
  const p = pages();
  if (!p.length) {
    $('#pagetabs').innerHTML = '<span class="nopage">No photos for this pass (e.g. no hint card): leave its codes blank.</span>';
    $('#pg').removeAttribute('src'); return;
  }
  page = Math.min(page, p.length - 1);
  $('#pagetabs').innerHTML = p.map((x, i) =>
    `<button class="${i === page ? 'on' : ''}" data-i="${i}">${esc(x.label)}</button>`).join('');
  $$('#pagetabs button').forEach(b => b.onclick = () => { page = +b.dataset.i; renderPages(); });
  const src = '/img/' + encodeURIComponent(p[page].file) + (turned[p[page].file] ? `?v=${turned[p[page].file]}` : '');
  if ($('#pg').getAttribute('src') !== src) { $('#pg').onload = () => applyView(true); $('#pg').src = src; }
  else applyView();
}

// ------------------------------------------------------------------ box editor
const toArr = s => s.split('/').flatMap(r => r.split(',')).map(c => c === '_' ? '' : c);
const toStr = a => [0, 3, 6].map(i => a.slice(i, i + 3).map(c => c === '' ? '_' : c).join(',')).join('/');

function renderBoxes() {
  $('#boxes').innerHTML = rec.boxes.map((b, i) => {
    const cells = toArr(b.cells);
    return `<div class="box" data-i="${i}">
      <div class="boxhead">
        <span class="bid">Box ${b.box_id}</span>
        <input class="ord ${b.order_source === 'evidence' ? 'ev' : ''}" inputmode="numeric"
               title="box_order: leave empty for the default; type a number only with visible evidence (numbers, arrows, &quot;try 2&quot;)"
               value="${b.order_source === 'evidence' && b.box_order != null ? b.box_order : ''}">
        <label title="checked_sums: line sums written beside, under or inside this box">
          <input type="checkbox" class="chk" ${b.checked_sums ? 'checked' : ''}>sums</label>
        ${CB.filled_at_mid ? `<label class="mid" title="filled_at_mid: did this box already have digits in the mid-period photo? 1 yes · 0 no · ? that part isn't visible · — no mid-period photo"
          >mid <select class="midsel">${['', ...CB.filled_at_mid].map(v => `<option value="${v}" ${v === (b.filled_at_mid || '') ? 'selected' : ''}>${v || '—'}</option>`).join('')}</select></label>` : ''}
        <span class="flags"></span>
        ${b.box_id > 12 ? '<button class="rm" title="Remove this extra box">×</button>' : ''}
      </div>
      <div class="grid">${cells.map((c, j) =>
        `<input class="cell ${c === '?' ? 'q' : ''}" data-c="${j}" value="${esc(c)}" autocomplete="off" aria-label="box ${b.box_id} c${j + 1}">`).join('')}</div>
      <input class="bnotes" placeholder="notes (location, ink, overwrites…)" value="${esc(b.notes)}">
    </div>`;
  }).join('');

  $$('.box').forEach(el => {
    const i = +el.dataset.i, b = rec.boxes[i];
    $('.ord', el).oninput = e => {
      const v = e.target.value.trim();
      if (/^\d+$/.test(v)) { b.box_order = +v; b.order_source = 'evidence'; }
      else { b.box_order = null; b.order_source = 'default'; }
      e.target.classList.toggle('ev', b.order_source === 'evidence');
      changed();
    };
    $('.chk', el).onchange = e => { b.checked_sums = e.target.checked ? 1 : 0; changed(); };
    const mid = $('.midsel', el);
    if (mid) mid.onchange = e => { b.filled_at_mid = e.target.value; changed(); };
    $('.bnotes', el).oninput = e => { b.notes = e.target.value; changed(); };
    const rm = $('.rm', el);
    if (rm) rm.onclick = () => {
      if (toArr(b.cells).some(c => c) && !confirm(`Box ${b.box_id} has digits. Remove it?`)) return;
      rec.boxes.splice(i, 1); changed(); renderBoxes(); };
    $$('.cell', el).forEach(c => {
      c.onkeydown = cellKey;
      c.ondblclick = () => { c.classList.add('free'); c.select(); };
      c.oninput = () => {               // only reached in free (10+) mode or on paste
        c.value = c.value.replace(/[^0-9?]/g, '').slice(0, 2); setCell(c, c.value);
      };
      c.onblur = () => c.classList.remove('free');
      c.onfocus = () => c.select();
    });
  });
  renderBoxFlags();
}

function setCell(input, v) {
  const box = input.closest('.box'), b = rec.boxes[+box.dataset.i];
  const a = toArr(b.cells); a[+input.dataset.c] = v; b.cells = toStr(a);
  input.value = v; input.classList.toggle('q', v === '?');
  changed();
}

function cellAt(boxI, c) { return $(`.box[data-i="${boxI}"] .cell[data-c="${c}"]`); }

function move(input, dir) {
  const boxI = +input.closest('.box').dataset.i, c = +input.dataset.c;
  let tgt = null;
  if (dir === 'next') tgt = c < 8 ? cellAt(boxI, c + 1) : cellAt(boxI + 1, 0);
  else if (dir === 'prev') tgt = c > 0 ? cellAt(boxI, c - 1) : cellAt(boxI - 1, 8);
  else if (dir === 'up' && c >= 3) tgt = cellAt(boxI, c - 3);
  else if (dir === 'down' && c <= 5) tgt = cellAt(boxI, c + 3);
  if (tgt) tgt.focus();
}

function cellKey(e) {
  const c = e.target;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (c.classList.contains('free')) {
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); c.classList.remove('free'); move(c, 'next'); }
    return;
  }
  const k = e.key;
  if (/^[0-9]$/.test(k) || k === '?') { e.preventDefault(); setCell(c, k); move(c, 'next'); }
  else if (k === '_' || k === ' ' || k === '-') { e.preventDefault(); setCell(c, ''); move(c, 'next'); }
  else if (k === 'Backspace') { e.preventDefault(); if (c.value) setCell(c, ''); else move(c, 'prev'); }
  else if (k === 'Delete') { e.preventDefault(); setCell(c, ''); }
  else if (k === 'ArrowRight') { e.preventDefault(); move(c, 'next'); }
  else if (k === 'ArrowLeft') { e.preventDefault(); move(c, 'prev'); }
  else if (k === 'ArrowUp') { e.preventDefault(); move(c, 'up'); }
  else if (k === 'ArrowDown') { e.preventDefault(); move(c, 'down'); }
  else if (k.length === 1) e.preventDefault();   // ignore anything else typed
}

function renderBoxFlags() {
  if (!computed || pass !== 'worksheet') return;
  const byId = Object.fromEntries(computed.boxes.map(b => [b.box_id, b]));
  $$('.box').forEach(el => {
    const b = rec.boxes[+el.dataset.i], f = byId[b.box_id];
    if (!f) return;
    el.classList.toggle('filled', f.filled);
    $('.flags', el).innerHTML = (f.flag_invalid ? '<span class="badge inv" title="flag_invalid: a repeated digit or a digit outside 1–9">invalid</span>' : '')
      + (f.flag_copy ? '<span class="badge copy" title="flag_copy: identical to an earlier box (rotations/reflections don\'t count)">copy</span>' : '');
    const ord = $('.ord', el);
    ord.placeholder = f.filled && f.order_source === 'default' ? f.box_order : '';
  });
}

$('#addbox').onclick = () => {
  const id = Math.max(...rec.boxes.map(b => b.box_id)) + 1;
  rec.boxes.push({box_id: id, cells: '_,_,_/_,_,_/_,_,_', box_order: null,
                  order_source: 'default', checked_sums: 0, notes: '',
                  ...(CB.filled_at_mid ? {filled_at_mid: ''} : {})});
  changed(); renderBoxes();
  cellAt(rec.boxes.length - 1, 0).focus();
  toast(`Box ${id} added: note where on the page it was drawn`);
};

// ------------------------------------------------------------------ computed
function fmt(v) { return v == null ? '—' : (typeof v === 'number' && !Number.isInteger(v)) ? v.toFixed(2) : v; }

function renderComputed() {
  if (!computed) return;
  $('#problems').textContent = (computed.problems || []).join(' · ');
  if (pass === 'worksheet') {
    renderBoxFlags();
    $('#measures').innerHTML = CB.measures.map(k =>
      `<div class="m" title="${esc(CB.measure_text[k])}"><span>${k}</span><span>${fmt(computed.measures[k])}</span></div>`).join('');
  }
  // Seeds that can be read off the digits: where the boxes first show them.
  $$('[data-suggest]').forEach(el => {
    const k = el.dataset.suggest;
    if (!computed.seed_boxes || !(k in computed.seed_boxes)) { el.textContent = ''; return; }
    const b = computed.seed_boxes[k];
    el.textContent = b == null ? 'boxes: none' : `boxes: box ${b}`;
    el.title = 'From the transcribed digits (box_order). Use it unless a note on the page says otherwise.';
  });
  const d = $('#derived');
  const dv = Array.isArray(CB.derived) ? Object.fromEntries(CB.derived.map(k => [k, 'warmup'])) : (CB.derived || {});
  const mine = Object.keys(dv).filter(k => dv[k] === pass);
  if (d) d.innerHTML = mine.map(k => `<div title="${esc(CB.derived_text?.[k] || '')}">${k} <span class="sub">(${esc(CB.derived_text?.[k] || 'derived')})</span>: <b>${fmt(computed.derived?.[k])}</b></div>`).join('');
}

// ------------------------------------------------------------------ judged codes
function renderCodes() {
  $('#codes-title').textContent = 'Judged codes: ' + (CB.pass_labels[pass] || pass).toLowerCase();
  const fields = CB.fields.filter(f => f.pass === pass);
  const codes = rec.codes;
  $('#codes').innerHTML = fields.map(f => {
    const v = codes[f.name] ?? '';
    let input = '';
    if (f.type === 'enum') {
      // Seeds list box numbers only up to this student's box count (at least 12).
      const nBox = Math.max(12, (rec.boxes || []).length);
      const vals = f.seed ? f.values.filter(x => !/^\d+$/.test(x) || +x <= nBox || x === v) : f.values;
      input = `<select data-f="${f.name}"><option value="">—</option>${vals.map(x =>
        `<option value="${esc(x)}" ${x === v ? 'selected' : ''} title="${esc(f.value_text?.[x] || '')}">${esc(f.value_labels?.[x] || x)}</option>`).join('')}</select>`
        + (f.seed ? `<span class="suggest" data-suggest="${f.name}"></span>` : '');
    } else if (f.type === 'int') {
      input = `<input type="number" min="1" data-f="${f.name}" value="${esc(v)}" placeholder="box_order">`;
    } else {
      input = `<textarea data-f="${f.name}" rows="2">${esc(v)}</textarea>`;
    }
    const ev = f.evidence ? `<textarea data-f="${f.evidence}" rows="2" placeholder="Evidence: what you saw and where">${esc(codes[f.evidence] ?? '')}</textarea>` : '';
    const guide = f.guide ? `<span class="info" title="${esc(f.guide)}">ⓘ</span>` : '';
    const details = f.guide || f.value_text ? `<details><summary>codebook</summary>${
      f.value_text ? (f.seed ? ['1', 'PAGE', 'NO', 'UNK'] : f.values).map(x => `${x}: ${f.value_text[x] || ''}`).join('\n') + '\n\n' : ''}${esc(f.guide || '')}</details>` : '';
    return `<div class="field"><div class="lab">${esc(f.label)} <code>${f.name}</code> ${guide}</div>
      <div class="help">${esc(f.help)}</div>${input}<div class="def" data-def="${f.name}"></div>${ev}${details}</div>`;
  }).join('') + '<div class="derived" id="derived"></div>';

  $$('#codes [data-f]').forEach(el => {
    const ev = el.tagName === 'SELECT' ? 'onchange' : 'oninput';
    el[ev] = () => { rec.codes[el.dataset.f] = el.value; showDef(el.dataset.f); changed(); };
  });
  fields.forEach(f => showDef(f.name));
}

function showDef(name) {
  const f = CB.fields.find(f => f.name === name), d = $(`[data-def="${name}"]`);
  if (f?.seed) return;   // the dropdown labels say it all
  if (f && d && f.value_text) d.textContent = rec.codes[name] ? `${rec.codes[name]}: ${f.value_text[rec.codes[name]] || ''}` : '';
}

// ------------------------------------------------------------------ viewer (zoom / pan)
let view = {};   // page index -> {s, x, y}
function applyView(fit = false) {
  const img = $('#pg'), st = $('#stage');
  if (!img.naturalWidth) return;
  if (fit || !view[page]) {
    const s = Math.min(st.clientWidth / img.naturalWidth, st.clientHeight / img.naturalHeight);
    view[page] = {s, x: (st.clientWidth - img.naturalWidth * s) / 2, y: (st.clientHeight - img.naturalHeight * s) / 2};
  }
  const v = view[page];
  img.style.transform = `translate(${v.x}px, ${v.y}px) scale(${v.s})`;
}
function zoomAt(f, cx, cy) {
  const v = view[page]; if (!v) return;
  const s = Math.min(8, Math.max(0.05, v.s * f));
  v.x = cx - (cx - v.x) * (s / v.s); v.y = cy - (cy - v.y) * (s / v.s); v.s = s; applyView();
}
$('#stage').addEventListener('wheel', e => {
  e.preventDefault();
  const r = $('#stage').getBoundingClientRect();
  zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX - r.left, e.clientY - r.top);
}, {passive: false});
let drag = null;
$('#stage').onmousedown = e => { drag = {x: e.clientX, y: e.clientY}; $('#stage').classList.add('drag'); };
window.addEventListener('mousemove', e => {
  if (!drag || !view[page]) return;
  view[page].x += e.clientX - drag.x; view[page].y += e.clientY - drag.y;
  drag = {x: e.clientX, y: e.clientY}; applyView();
});
window.addEventListener('mouseup', () => { drag = null; $('#stage').classList.remove('drag'); });
$('#stage').ondblclick = e => { const r = $('#stage').getBoundingClientRect(); zoomAt(2, e.clientX - r.left, e.clientY - r.top); };
const centre = () => [$('#stage').clientWidth / 2, $('#stage').clientHeight / 2];
$('#zin').onclick = () => zoomAt(1.4, ...centre());
$('#zout').onclick = () => zoomAt(1 / 1.4, ...centre());
$('#zfit').onclick = () => applyView(true);
const turned = {};
$('#turn').onclick = async () => {
  const p = pages()[page]; if (!p) return;
  const r = await fetch('/api/turn', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                      body: JSON.stringify({file: p.file})});
  if (!r.ok) { toast('Could not turn this photo'); return; }
  turned[p.file] = Date.now(); view[page] = null; renderPages();
};
window.addEventListener('resize', () => applyView());

// ------------------------------------------------------------------ top bar
function step(d) {
  const i = STUDENTS.findIndex(s => s.tracking === cur);
  const n = STUDENTS[Math.min(STUDENTS.length - 1, Math.max(0, i + d))];
  if (n && n.tracking !== cur) open(n.tracking);
}
$('#prev').onclick = () => step(-1);
$('#next').onclick = () => step(1);
$('#done').onclick = () => {
  rec.status[pass] = rec.status[pass] === 'done' ? 'in_progress' : 'done';
  renderDone(); changed();
};
$('#export').onclick = async () => {
  await flush();
  const r = await (await fetch('/api/export', {method: 'POST'})).json();
  toast(`Exported: ${r.students} and ${r.boxes}`, 6000);
};
document.addEventListener('keydown', e => {
  if (e.altKey && e.key === 'ArrowRight') { e.preventDefault(); step(1); }
  else if (e.altKey && e.key === 'ArrowLeft') { e.preventDefault(); step(-1); }
  else if (e.key.toLowerCase() === 'f' && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) applyView(true);
});

function toast(msg, ms = 2500) {
  const t = $('#toast'); t.textContent = msg; t.classList.add('show');
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), ms);
}

boot();
