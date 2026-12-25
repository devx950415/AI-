"use strict";
const $ = (id) => document.getElementById(id);
const DOCS = { design: "設計図", construction: "施工図" };
const TABS = ["Takeoff", "Compare", "Spec", "Cost", "Actual"];
const MAX_MB = 30, LIMIT = 1e9;  // 上限はサーバーと同じ
const calm = matchMedia("(prefers-reduced-motion: reduce)");
/** 計算方法ごとの式。項目名はそのまま入力欄に、それ以外は記号として並べる。 */
const METHODS = {
  volume: ["長さ×幅×高さ×箇所数", ["length_m", "×", "width_m", "×", "height_m", "×", "count"]],
  area: ["長さ×幅×箇所数", ["length_m", "×", "width_m", "×", "count"]],
  side_area: ["2×(長さ+幅)×高さ×箇所数", ["2 × (", "length_m", "+", "width_m", ") ×", "height_m", "×", "count"]],
  section: ["平均断面積×長さ×箇所数", ["(", "area1_m2", "+", "area2_m2", ") ÷ 2 ×", "length_m", "×", "count"]],
  length: ["長さ×箇所数", ["length_m", "×", "count"]],
  count: ["個数", ["count"]],
  mass: ["長さ×本数×単位質量", ["length_m", "×", "count", "×", "unit_mass_kg_m", "÷ 1000"]],
  stated: ["図面に書かれた数量", ["stated_quantity"]],
};
const FIELDS = { length_m: ["長さ", "m"], width_m: ["幅", "m"], height_m: ["高さ・厚さ", "m"], area1_m2: ["断面積1", "m²"], area2_m2: ["断面積2", "m²"],
  count: ["箇所数", ""], unit_mass_kg_m: ["単位質量", "kg/m"], stated_quantity: ["記載数量", ""] };
const CONF = { high: "高", medium: "中", low: "低" };
const FLAGS = { same: ["一致", "done"], more: ["施工図で増", "diff"], less: ["施工図で減", "diff"], changed: ["寸法・規格の違い", "diff"], missing: ["施工図に見当たらない", "bad"],
  added: ["設計図にない", "bad"], table: ["数量表と計算が違う", "bad"], unit: ["単位が違う", "bad"], incomplete: ["数量が未確定", "bad"] };
const RESULTS = { ok: ["基準内", "done"], ng: ["基準外", "bad"], unknown: ["値の記載なし", "mid"] };
const fresh = () => ({ job: null, pages: [], docs: {}, basis: "design", doc: "design", view: null, zoom: 1, only: { takeoff: false, compare: true },
  more: false, calc: null, actual: [], links: {}, undo: null, added: 0, dirty: false, rates: { temporary: 5, site: 10, general: 10, tax: 10 } });
let state = fresh(), prices = [], ai = false;

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else if (k in node) node[k] = v;
    else node.setAttribute(k, v);
  }
  node.append(...children.filter((c) => c != null && c !== false));
  return node;
}
const button = (label, onclick, className = "btn", props = {}) => el("button", { type: "button", className, onclick, ...props }, label);
const yen = (v) => Number(v).toLocaleString("ja-JP");
const signed = (v, format = yen) => (Number(v) > 0 ? "+" : Number(v) < 0 ? "−" : "") + format(Math.abs(v));
const digits = (unit) => (unit === "t" ? 3 : /^(m|m2|m3|kg)$/.test(unit) ? 2 : 0);
const qty = (v, unit) => Number(v).toLocaleString("ja-JP", { minimumFractionDigits: digits(unit), maximumFractionDigits: 3 });
const plain = (v) => (v == null ? "" : String(Number(v)));
const comma = (v) => (v == null ? "" : yen(v));
const unitText = (u) => u.replace("m3", "m³").replace("m2", "m²");
const unitOf = (u) => el("small", { className: "unit" }, unitText(u));
const nameOf = (x) => [x.name, x.spec].filter(Boolean).join("　") || "名称未入力";
const tag = ([text, tone]) => el("span", { className: `state ${tone}` }, text);
const say = (text) => { $("live").textContent = text; };
/** 全角の数字や「，」も受け付ける。空ならnull、数字でない・大きすぎるときはundefined。 */
function toNumber(text) {
  const s = text.normalize("NFKC").replace(/[,\s]/g, "").replace(/^[ー−–]/, "-");
  return s === "" ? null : /^-?(\d+\.?\d*|\.\d+)$/.test(s) && Math.abs(s) <= LIMIT ? s : undefined;
}
const saved = { get(k) { try { return localStorage.getItem(`sekisan.${k}`); } catch { return null; } }, set(k, v) { try { localStorage.setItem(`sekisan.${k}`, v); } catch { /* 保存できなくても使える */ } } };

async function api(path, options) {
  let res;
  try { res = await fetch(path, options); } catch { throw new Error("サーバーに接続できませんでした。"); }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `入力内容を処理できませんでした（${res.status}）。`);
  }
  return res;
}
/** 利用者に見せる説明。プログラム内部の英語のエラーは、そのまま出さない。 */
function explain(err) {
  if (!(err instanceof TypeError || err instanceof SyntaxError || err instanceof ReferenceError)) return err.message;
  console.error(err); checkServer();
  return "画面の処理でエラーが起きました。アプリを起動し直し、ページを読み込み直してください。";
}
/** 動いているプログラムが画面より古いと、一部の機能が動かない。気づけるように上に案内を出す。 */
let build;
async function checkServer() {
  try {
    const status = await (await api("api/status")).json(), old = !status.build || status.stale;
    build ??= status.build;
    if (!old && build !== status.build) $("stale").replaceChildren(el("b", {}, "ページの読み込み直しが必要です。"), "アプリが新しくなりました。直した内容が残っている場合は、Excelに出力してから読み込み直してください。");
    $("stale").hidden = !old && build === status.build;
    return status;
  } catch { return null; }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) checkServer(); });
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
let toastTimer;
function toast(message, action) {
  $("toastText").textContent = message;
  $("toastAction").hidden = !action;
  if (action) { $("toastAction").textContent = action[0]; $("toastAction").onclick = () => { $("toast").classList.remove("show"); action[1](); }; }
  $("toast").classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("show"), action ? 9000 : 5000);
}
function show(view) {
  for (const id of ["start", "progress", "work"]) $(id).hidden = id !== view;
  const work = view === "work";
  document.body.classList.toggle("working", work);
  for (const id of ["barTitle", "restart", "excel"]) $(id).hidden = !work;
  $("resume").hidden = work || !state.job || view === "progress";
  document.title = work ? `${$("drawingTitle").textContent} - AI積算` : "AI積算 テスト版";
  scrollTo(0, 0);
}

/* ---------- 開始画面 ---------- */
const picked = {};
function fail(id, message) { $(id).textContent = message; $(id).hidden = !message; }
function pick(doc, file) {
  const id = doc === "design" ? "Design" : "Construction";
  const problem = !file ? "" : !/\.pdf$/i.test(file.name) ? "PDFファイルを選んでください。CADデータは、PDFに書き出すと使えます。" : file.size > MAX_MB * 1024 * 1024 ? `${MAX_MB}MBを超えています。必要なページだけに分けてください。` : "";
  fail(`error${id}`, problem);
  if (problem) file = null;
  if (file) picked[doc] = file; else delete picked[doc];
  $(`name${id}`).textContent = file ? file.name : "未選択";
  $(`slot${id}`).classList.toggle("has", !!file);
  $(`pick${id}`).textContent = file ? "別のPDFを選ぶ" : "PDFを選ぶ";
  $(`clear${id}`).hidden = !file;
  const any = Object.keys(picked).length > 0;
  // 次に押すボタンだけを青くする
  for (const x of ["Design", "Construction"]) $(`pick${x}`).classList.toggle("primary", ai && !any);
  $("analyze").disabled = !any || !ai;
}
for (const [doc, id] of [["design", "Design"], ["construction", "Construction"]]) {
  const slot = $(`slot${id}`), input = $(`file${id}`);
  input.addEventListener("change", () => { if (input.files[0]) pick(doc, input.files[0]); input.value = ""; });
  $(`clear${id}`).addEventListener("click", () => { pick(doc, null); input.focus(); });
  for (const type of ["dragenter", "dragover"]) slot.addEventListener(type, (e) => { e.preventDefault(); if (ai) slot.classList.add("over"); });
  for (const type of ["dragleave", "drop"]) slot.addEventListener(type, (e) => { e.preventDefault(); slot.classList.remove("over"); });
  slot.addEventListener("drop", (e) => { if (ai && e.dataTransfer.files[0]) pick(doc, e.dataTransfer.files[0]); });
}
for (const type of ["dragover", "drop"]) addEventListener(type, (e) => e.preventDefault());  // 欄の外に落としても、画面がPDFに切り替わらないようにする
function noteSettings() { $("settingsNote").textContent = `分野：${$("field").selectedOptions[0].textContent}${$("instructions").value.trim() ? "、補足あり" : ""}`; }
$("field").addEventListener("change", noteSettings); $("instructions").addEventListener("input", noteSettings);

$("upload").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = new FormData();
  for (const doc of Object.keys(DOCS)) if (picked[doc]) body.append(doc, picked[doc]);
  body.append("field", $("field").value);
  body.append("instructions", $("instructions").value);
  fail("readError", ""); $("analyze").disabled = true;
  try {
    const { job_id } = await (await api("api/analyze", { method: "POST", body })).json();
    $("progressFiles").textContent = Object.keys(DOCS).filter((d) => picked[d]).map((d) => `${DOCS[d]}：${picked[d].name}`).join("　");
    await follow(job_id);
    $("analyze").textContent = "読み取りを始める";
    for (const doc of Object.keys(DOCS)) pick(doc, null);
  } catch (err) {  // 選んだファイルは残し、そのままやり直せるようにする
    show("start"); fail("readError", explain(err));
    $("analyze").textContent = "もう一度読み取る"; $("analyze").disabled = false; $("analyze").focus();
  }
});
async function follow(id) {
  let failures = 0, step = -1, began = Date.now();
  const tick = () => { const s = Math.max(0, Math.round((Date.now() - began) / 1000)); $("elapsed").textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
  const clock = setInterval(tick, 1000);
  tick(); show("progress"); $("progressTitle").focus();
  try {
    for (;;) {
      let job;
      try { job = await (await api(`api/jobs/${id}`)).json(); failures = 0; }
      catch (err) { if (++failures >= 5) throw err; }
      if (job?.status === "done") return open(id, job);
      if (job?.status === "error") throw new Error(job.error);
      if (job && job.step !== step) {
        step = job.step; began = Date.now() - job.seconds * 1000;
        $("steps").replaceChildren(...job.steps.map((text, i) => el("li", { className: i === step ? "now" : "" }, text, el("span", {}, i < step ? "完了" : i === step ? "処理中" : "待機中"))));
        say(job.steps[step]);
      }
      await new Promise((r) => setTimeout(r, 1500));
    }
  } finally { clearInterval(clock); }
}
let samples = [];
const chosen = () => samples.find((x) => x.id === document.querySelector("#samples input:checked").value);
const sceneOf = (id) => `scenes/${id}.svg`;
function showSample() {
  const s = chosen(), file = (name, label) => el("a", { href: `api/samples/${s.id}/${name}` }, label);
  for (const p of $("samples").children) p.classList.toggle("on", p.dataset.field === s.id);
  $("samples").querySelector(".on").append($("sampleBody"));
  $("sampleTitle").textContent = `${s.field}のサンプル`; $("sampleText").textContent = s.title;
  $("samplePreview").src = `api/samples/${s.id}/preview.png`; $("samplePreview").alt = `${s.field}のサンプル設計図`;
  $("sampleFiles").replaceChildren("元のファイル", file("design.pdf", "設計図"), file("construction.pdf", "施工図"), file("actual.xlsx", "見積書"));
}
$("openSample").addEventListener("click", async () => {
  fail("sampleError", ""); $("openSample").disabled = true;
  try {
    const { job_id } = await (await api(`api/samples/${chosen().id}`, { method: "POST" })).json();
    open(job_id, await (await api(`api/jobs/${job_id}`)).json());
  } catch (err) { fail("sampleError", explain(err)); }
  $("openSample").disabled = false;
});
$("restart").addEventListener("click", () => show("start"));
$("resume").addEventListener("click", () => { show("work"); applyView(); });

function open(id, job) {
  const r = job.result, first = r.docs.design ? "design" : "construction", both = Object.keys(r.docs).length > 1;
  state = Object.assign(fresh(), { job: id, pages: job.pages, docs: r.docs, actual: r.actual, basis: first, doc: first, view: { doc: first, page: 1 } });
  const doc = r.docs[first];
  const field = samples.find((x) => x.field === r.field)?.id || "building";
  $("scene").src = sceneOf(field); $("scene").dataset.field = field;
  $("drawingTitle").textContent = doc.title || "図面名の記載なし";
  $("drawingInfo").textContent = [r.field, doc.scale && `縮尺 ${doc.scale}`, job.demo ? "架空のサンプル（読み取り結果は用意済み。計算と判定はその場で実行）" : `読み取り ${job.seconds}秒`,
    r.usage?.usd != null && `AI利用料の概算 $${r.usage.usd}`].filter(Boolean).join("　");
  $("basis").value = first; $("basisLabel").hidden = !both; $("basisText").textContent = both ? "" : `${DOCS[first]}の数量で集計`;
  $("linkBox").open = false; $("notes").open = false; $("costTable").tBodies[0].replaceChildren(); $("totals").tBodies[0].replaceChildren();
  for (const list of [takeoff, compare, spec]) list.reset();
  shownTotal = null;
  show("work"); selectTab("Takeoff"); renderPages(); renderTakeoff(); runCalc();
  $("drawingTitle").focus({ preventScroll: true });
  zoomTo(whole());
  const start = nextOpen(first, -1);  // 最初の要確認の行を開いた状態から始める（狭い画面では、先に全体の状況を見せる）
  if (start >= 0 && !narrow.matches) takeoff.show(keyOf(first, start));
}

/* ---------- 図面 ---------- */
const narrow = matchMedia("(max-width: 1000px)");
const autoZoom = () => $("zoomAuto").getAttribute("aria-pressed") === "true";
const pageNow = () => state.pages.find((p) => p.doc === state.view.doc && p.number === state.view.page);
const base = () => Math.max(100, $("viewer").offsetWidth - 28);  // 等倍（幅いっぱい）のときの図面の幅
const whole = () => { const p = pageNow(); return Math.min(1, ($("viewer").offsetHeight - 28) * p.width / (base() * p.height)); };
$("pageImage").addEventListener("error", () => { if (state.job) { toast("図面の画像を読み込めません。アプリを起動し直した場合は、図面をもう一度開いてください。"); checkServer(); } });
function renderPages() {
  const { view } = state;
  $("pageTabs").replaceChildren(...Object.keys(state.docs).map((doc) => el("div", { role: "group", "aria-label": DOCS[doc] }, el("span", {}, DOCS[doc]),
    ...state.pages.filter((p) => p.doc === doc).map((p) => button(String(p.number), () => { state.view = { doc, page: p.number }; renderPages(); }, "",
      { "aria-pressed": String(doc === view.doc && p.number === view.page), "aria-label": `${DOCS[doc]} ${p.number}ページ` })))));
  const p = pageNow(), src = `api/jobs/${state.job}/${view.doc}/${view.page}.png`, mark = $("mark");
  if ($("pageImage").getAttribute("src") !== src) $("pageImage").src = src;
  $("pageImage").style.aspectRatio = `${p.width} / ${p.height}`;
  $("canvas").style.width = `${state.zoom * base()}px`;
  mark.hidden = !view.bbox?.length;
  if (!mark.hidden) {
    const [x1, y1, x2, y2] = view.bbox.map((v) => v * 100);
    const spot = `${view.doc}${view.page}${view.bbox}`;
    if (mark.dataset.spot !== spot) { mark.dataset.spot = spot; if (!calm.matches) mark.animate?.([{ transform: "scale(1.25)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 320, easing: "cubic-bezier(.2,.8,.3,1)" }); }
    Object.assign(mark.style, { left: `calc(${x1}% - 5px)`, top: `calc(${y1}% - 5px)`, width: `calc(${x2 - x1}% + 10px)`, height: `calc(${y2 - y1}% + 10px)` });
  }
}
/** 根拠が見える位置と大きさに合わせる。 */
function applyView() {
  const v = $("viewer"), { bbox } = state.view;
  if (!v.offsetWidth) return;
  if (bbox?.length && autoZoom()) {
    const p = pageNow(), w = bbox[2] - bbox[0], h = (bbox[3] - bbox[1]) * p.height / p.width;
    state.zoom = Math.min(2.4, Math.max(1, Math.min(0.92 / w, 0.6 * v.offsetHeight / (h * base()))));
  }
  renderPages();
  if (!bbox?.length) return;
  const c = $("canvas");
  v.scrollLeft = c.offsetLeft + (bbox[0] + bbox[2]) / 2 * c.offsetWidth - v.clientWidth / 2;
  v.scrollTop = c.offsetTop + (bbox[1] + bbox[3]) / 2 * c.offsetHeight - v.clientHeight / 2;
}
function point(doc, at, cite = []) {
  const known = at?.page && state.pages.some((p) => p.doc === doc && p.number === at.page);
  state.view = known ? { doc, page: at.page, bbox: at.bbox } : { ...state.view, bbox: null };
  $("cite").replaceChildren(...cite.filter(Boolean).map((text, i) => el(i ? "span" : "b", {}, text)));
  applyView();
}
function zoomTo(zoom, x = $("viewer").clientWidth / 2, y = $("viewer").clientHeight / 2) {
  const v = $("viewer"), c = $("canvas"), fx = (v.scrollLeft + x - c.offsetLeft) / c.offsetWidth, fy = (v.scrollTop + y - c.offsetTop) / c.offsetHeight;
  if (!v.offsetWidth) return;
  state.zoom = Math.min(6, Math.max(whole(), zoom));
  renderPages();
  v.scrollLeft = c.offsetLeft + fx * c.offsetWidth - x; v.scrollTop = c.offsetTop + fy * c.offsetHeight - y;
}
$("zoomIn").addEventListener("click", () => zoomTo(state.zoom * 1.4));
$("zoomOut").addEventListener("click", () => zoomTo(state.zoom / 1.4));
$("zoomFit").addEventListener("click", () => zoomTo(whole()));
$("zoomAuto").addEventListener("click", () => { $("zoomAuto").setAttribute("aria-pressed", String(!autoZoom())); saved.set("autozoom", autoZoom()); applyView(); });
$("zoomAuto").setAttribute("aria-pressed", String(saved.get("autozoom") !== "false"));
$("viewer").addEventListener("wheel", (e) => {
  if (!e.ctrlKey && !e.metaKey) return;
  e.preventDefault(); const r = $("viewer").getBoundingClientRect();
  zoomTo(state.zoom * Math.exp(-e.deltaY / 300), e.clientX - r.left, e.clientY - r.top);
}, { passive: false });
$("viewer").addEventListener("keydown", (e) => {
  const act = { "+": () => zoomTo(state.zoom * 1.4), ";": () => zoomTo(state.zoom * 1.4), "=": () => zoomTo(state.zoom * 1.4), "-": () => zoomTo(state.zoom / 1.4), 0: () => zoomTo(whole()) }[e.key];
  if (act && !e.ctrlKey && !e.metaKey) { e.preventDefault(); act(); }
});
$("viewer").addEventListener("pointerdown", (e) => {
  const v = $("viewer");
  if (e.pointerType !== "mouse" || e.button || e.offsetX > v.clientWidth && e.target === v) return;
  const from = [e.clientX, e.clientY, v.scrollLeft, v.scrollTop];
  const move = (m) => { v.scrollLeft = from[2] - m.clientX + from[0]; v.scrollTop = from[3] - m.clientY + from[1]; };
  const stop = () => { v.classList.remove("drag"); v.removeEventListener("pointermove", move); };
  v.setPointerCapture(e.pointerId); v.classList.add("drag"); v.addEventListener("pointermove", move);
  v.addEventListener("pointerup", stop, { once: true }); v.addEventListener("pointercancel", stop, { once: true });
});
new ResizeObserver(() => { if (state.job && !$("work").hidden && $("viewer").offsetWidth) { state.zoom = Math.max(state.zoom, whole()); applyView(); } }).observe($("viewer"));

/** 狭い画面では、図面を画面いっぱいに開く。閉じると、開いたボタンに戻る。 */
let opener = null;
const BEHIND = ["bar", "strip", "data"];
function look(doc, at, cite) {
  if (narrow.matches) {
    opener = document.activeElement;
    $("sheet").classList.add("open"); $("sheet").setAttribute("role", "dialog"); $("sheet").setAttribute("aria-modal", "true");
    for (const id of BEHIND) $(id).inert = true;
    $("closeSheet").focus();
  }
  point(doc, at, cite);
}
function closeSheet() {
  if (!$("sheet").classList.contains("open")) return;
  $("sheet").classList.remove("open"); $("sheet").removeAttribute("role"); $("sheet").removeAttribute("aria-modal");
  for (const id of BEHIND) $(id).inert = false;
  if (opener?.isConnected) { opener.focus({ preventScroll: true }); opener.scrollIntoView({ block: "nearest" }); }
}
$("closeSheet").addEventListener("click", closeSheet);
$("sheet").addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
narrow.addEventListener("change", closeSheet);
const lookButton = (doc, at, cite, label = "図面で見る") => (at?.page ? button(label, () => look(doc, at, cite), "btn", { "aria-label": `${cite[0]}を${DOCS[doc]}で見る` }) : null);

/* 左右の幅 */
function setSplit(percent) {
  const v = Math.round(Math.min(70, Math.max(25, percent)));
  $("split").style.setProperty("--left", `${v}%`); $("divider").setAttribute("aria-valuenow", v); saved.set("split", v);
}
setSplit(Number(saved.get("split")) || 42);
$("divider").addEventListener("pointerdown", (e) => {
  const d = $("divider"), box = $("split").getBoundingClientRect(), move = (m) => setSplit((m.clientX - box.left) / box.width * 100);
  e.preventDefault(); d.setPointerCapture(e.pointerId); d.addEventListener("pointermove", move);
  for (const type of ["pointerup", "pointercancel"]) d.addEventListener(type, () => d.removeEventListener("pointermove", move), { once: true });
});
$("divider").addEventListener("keydown", (e) => {
  const by = { ArrowLeft: -3, ArrowRight: 3 }[e.key];
  if (by) { e.preventDefault(); setSplit(Number($("divider").getAttribute("aria-valuenow")) + by); }
});
$("divider").addEventListener("dblclick", () => setSplit(42));

/* ---------- 行を開いて直す表（数量計算書・比較・仕様書で共通） ---------- */
/** 行と開いた欄を使い回し、再計算しても入力中の欄やスクロール位置を失わないようにする。 */
function makeList(id, { detail, onshow, onhide }) {
  const table = $(id), body = table.tBodies[0], heads = [...table.tHead.rows[0].cells].map((c) => c.textContent), kept = new Map();
  const list = { key: null, pane: null, keys: [], body };
  const scroller = () => { const b = table.closest(".body"); return getComputedStyle(b).overflowY === "visible" ? document.scrollingElement : b; };
  const drop = () => {
    if (list.key == null) return;
    const row = kept.get(list.key);
    row?.tr.classList.remove("on"); row?.open.setAttribute("aria-expanded", "false");
    list.pane?.tr.remove(); list.key = list.pane = null;
  };
  function make(key) {
    const open = el("button", { type: "button", className: "open-row", "aria-expanded": "false" });
    const tr = el("tr", { className: "item", onclick: (e) => {
      if (open.contains(e.target)) { list.key === key ? list.hide() : list.show(key); } else if (!e.target.closest("button, a, input, select") && list.key !== key) list.show(key, { focus: true });
    } }, el("td", {}, open), ...heads.slice(1).map((label, i) => el("td", { className: table.tHead.rows[0].cells[i + 1].className, "data-l": id === "takeoffTable" ? "" : label })));
    if (id === "takeoffTable" || id === "specTable") for (const td of tr.cells) if (!td.dataset.l || td === tr.lastChild) td.removeAttribute("data-l");
    return { tr, open };
  }
  list.render = (rows, empty) => {
    const keys = rows.map((r) => r.key);
    if (list.key != null && !keys.includes(list.key)) drop();
    for (const key of kept.keys()) if (!String(key).startsWith("group:") && !keys.includes(key)) kept.delete(key);
    const nodes = []; let group;
    rows.forEach((r) => {
      if (r.group != null && r.group !== group) {
        group = r.group; const g = `group:${r.key}:${group}`;
        if (!kept.has(g)) kept.set(g, { tr: el("tr", { className: "group" }, el("th", { colSpan: heads.length, scope: "rowgroup" }, group || "工種の記載なし")) });
        nodes.push(kept.get(g).tr);
      }
      if (!kept.has(r.key)) kept.set(r.key, make(r.key));
      const { tr, open } = kept.get(r.key);
      open.replaceChildren(...r.main);
      r.cells.forEach((cell, i) => tr.cells[i + 1].replaceChildren(...cell.filter((c) => c != null && c !== false)));
      nodes.push(tr); if (r.key === list.key) nodes.push(list.pane.tr);
    });
    if (!rows.length) nodes.push(el("tr", {}, el("td", { colSpan: heads.length, className: "empty" }, ...empty)));
    if (nodes.length !== body.children.length || nodes.some((n, i) => n !== body.children[i])) {
      const active = body.contains(document.activeElement) ? document.activeElement : null, box = scroller(), top = box.scrollTop;
      body.replaceChildren(...nodes); box.scrollTop = top;
      if (active) (active.isConnected ? active : body.querySelector(".empty .btn, .open-row"))?.focus({ preventScroll: true });
    }
    list.keys = keys; list.pane?.update?.();
  };
  list.show = (key, { focus = false } = {}) => {
    const row = kept.get(key), box = scroller();
    if (!row) return;
    const before = row.tr.getBoundingClientRect().top;
    drop(); list.key = key;
    row.tr.classList.add("on"); row.open.setAttribute("aria-expanded", "true");
    list.refresh();
    box.scrollTop += row.tr.getBoundingClientRect().top - before;  // 上の行が閉じても、選んだ行を同じ高さに保つ
    list.pane.tr.scrollIntoView({ block: "nearest" }); row.tr.scrollIntoView({ block: "nearest" });
    if (focus) row.open.focus({ preventScroll: true });
    onshow?.(key);
  };
  list.refresh = () => {
    if (list.key == null) return;
    const made = detail(list.key), tr = el("tr", { className: "pane" }, el("td", { colSpan: heads.length }, ...made.nodes));
    list.pane?.tr.remove(); kept.get(list.key).tr.after(tr); list.pane = { tr, update: made.update }; made.update?.();
  };
  list.hide = () => { drop(); onhide?.(); };
  list.reset = () => { drop(); kept.clear(); body.replaceChildren(); };
  list.focusRow = () => kept.get(list.key)?.open.focus();
  body.addEventListener("keydown", (e) => {
    if (e.target.classList.contains("open-row")) {
      const at = list.keys.findIndex((k) => kept.get(k).open === e.target), to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: list.keys.length - 1 }[e.key];
      if (to == null) return;
      e.preventDefault(); if (list.keys[to] != null) list.show(list.keys[to], { focus: true });
    } else if (e.key === "Escape" && list.pane?.tr.contains(e.target)) { e.preventDefault(); list.focusRow(); }
  });
  return list;
}
function facts(pairs) {
  const dl = el("dl", { className: "facts" });
  for (const [k, ...v] of pairs.filter(Boolean)) dl.append(el("dt", {}, k), el("dd", {}, ...v));
  return dl;
}
const line = (...children) => el("div", {}, ...children);
function seg(id, options) {
  const focused = [...$(id).children].indexOf(document.activeElement);
  $(id).replaceChildren(...options.map(([label, count, on, act]) => el("button", { type: "button", "aria-pressed": String(on), onclick: act }, label, el("small", {}, count))));
  $(id).children[focused]?.focus();
}

/* ---------- 数量計算書 ---------- */
const keyOf = (doc, i) => `${doc}:${state.docs[doc].items[i].id}`;
const indexOf = (key) => { const [doc, id] = key.split(/:(.*)/); return state.docs[doc].items.findIndex((x) => x.id === id); };
const termsOf = (item) => METHODS[item.method][1];
const missing = (item) => termsOf(item).some((f) => FIELDS[f] && f !== "area2_m2" && item[f] == null);
const isOpen = (item) => missing(item) || (item.confidence !== "high" && !item.checked);
const countOpen = (doc) => state.docs[doc].items.filter(isOpen).length;
/** iより後ろの要確認の行。なければ先頭から探す。 */
function nextOpen(doc, i) {
  const items = state.docs[doc].items, order = [...items.keys()].slice(i + 1).concat([...items.keys()].slice(0, i + 1));
  return order.find((n) => isOpen(items[n])) ?? -1;
}
function labelOf(item, field) {
  if (field === "count" && item.method === "mass") return ["本数", "本"];
  if (field === "count" && item.method === "count") return ["個数", item.unit || "箇所"];
  if (field === "stated_quantity") return ["記載数量", unitText(item.unit || "")];
  return FIELDS[field];
}
function formula(item) {
  if (item.method === "section" && item.area2_m2 == null) return formula({ ...item, method: "one", terms: ["area1_m2", "×", "length_m", "×", "count"] });
  const parts = [];
  for (const t of item.terms || termsOf(item)) {
    if (!FIELDS[t]) parts.push(/^÷ 1000$/.test(t) ? "" : ` ${t} `);
    else parts.push(item[t] == null ? el("em", {}, "未入力") : plain(item[t]));
  }
  return el("span", { className: "formula" }, ...parts);
}
const methodName = (item) => (item.method === "section" && item.area2_m2 == null ? "断面積×長さ×箇所数" : METHODS[item.method][0]);
const amountOf = (doc, i) => { const l = state.calc?.lines[doc]?.[i]; return l && l.quantity != null ? [qty(l.quantity, l.unit), unitOf(l.unit)] : null; };
/** 図面を全画面で開いたときに、下に出す説明。 */
const citeOf = (doc, i) => { const x = state.docs[doc].items[i]; return [nameOf(x), x.evidence && `根拠：${x.evidence}`, `　計算：${formula(x).textContent.trim()}`]; };

const takeoff = makeList("takeoffTable", {
  detail: (key) => editor(state.doc, indexOf(key)),
  onshow: (key) => { const i = indexOf(key); point(state.doc, state.docs[state.doc].items[i], citeOf(state.doc, i)); if (state.only.takeoff) renderTakeoff(); },
  onhide: () => point(state.doc, null),
});
function renderTakeoff() {
  const { doc } = state, { items, warnings = [], summary } = state.docs[doc], open = countOpen(doc);
  seg("docTabs", Object.keys(state.docs).map((d) => [DOCS[d], `${state.docs[d].items.length}行`, d === doc, () => showDoc(d)]));
  seg("takeoffFilter", [["すべて", items.length, !state.only.takeoff, () => filterTakeoff(false)], ["要確認", open, state.only.takeoff, () => filterTakeoff(true)]]);
  $("notesTitle").textContent = warnings.length ? `${DOCS[doc]}全体の注意点 ${warnings.length}件` : `${DOCS[doc]}の概要`;
  $("notes").hidden = !warnings.length && !summary;
  $("notesList").replaceChildren(...[summary, ...warnings].filter(Boolean).map((w) => el("li", {}, w)));
  const rows = items.map((item, i) => ({ item, i, key: keyOf(doc, i) })).filter(({ item, key }) => !state.only.takeoff || isOpen(item) || key === takeoff.key).map(({ item, i, key }) => ({
    key, group: item.category,
    main: [el("b", {}, item.name || "名称未入力"), el("span", { className: "side" }, item.spec)],
    cells: [[formula(item), el("small", {}, methodName(item))], missing(item) ? [el("span", { className: "none" }, "未確定")] : amountOf(doc, i) || ["…"],
      missing(item) ? [tag(["値が不足", "bad"])] : item.checked ? [tag(["確認済み", "done"])] : item.confidence !== "high" ? [tag(["要確認", "mid"])] : [tag(["確度 高", ""])]],
  }));
  const next = afterReview();
  takeoff.render(rows, state.only.takeoff ? [`${DOCS[doc]}の要確認はすべて終わりました。`, next && el("br"), next && button(...next, "btn primary")] : ["行がありません。「行を追加」から入力できます。"]);
}
/** この図面の確認が終わったあとに進む先。 */
function afterReview() {
  const other = Object.keys(state.docs).find((d) => d !== state.doc && countOpen(d));
  if (other) return [`${DOCS[other]}の要確認へ進む（${countOpen(other)}行）`, () => reviewDoc(other)];
  if (state.calc?.compare?.different) return [`図面の比較へ進む（${state.calc.compare.different}件）`, () => goCompare()];
  return null;
}
function filterTakeoff(on) { state.only.takeoff = on; renderTakeoff(); if (takeoff.key == null && on) openFirst(); }
function openFirst(focus = false) { const i = nextOpen(state.doc, -1); if (i >= 0) takeoff.show(keyOf(state.doc, i), { focus }); }
function showDoc(doc) {
  if (doc !== state.doc) { state.doc = doc; state.view = { doc, page: 1 }; renderTakeoff(); applyView(); }
}
function reviewDoc(doc) { selectTab("Takeoff"); showDoc(doc); state.only.takeoff = true; renderTakeoff(); openFirst(true); }
function goItem(doc, i) { selectTab("Takeoff"); showDoc(doc); state.only.takeoff = false; renderTakeoff(); takeoff.show(keyOf(doc, i), { focus: true }); }

/** 数字の入力欄。数字以外は確定させず、赤く示す。 */
function figure(target, field, label, changed = edited, props = {}, format = plain) {
  const read = (text) => { const v = toNumber(text); return format === comma && v < 0 ? undefined : v; };  // 単価に負の数は使えない
  return el("input", { type: "text", inputMode: "decimal", autocomplete: "off", className: "figure", value: format(target[field]), "aria-label": label, "data-field": field, ...props,
    oninput: (e) => { const v = read(e.target.value); target[field] = v ?? null; e.target.toggleAttribute("aria-invalid", v === undefined); if (v === undefined) e.target.setAttribute("aria-invalid", "true"); changed(); },
    onblur: (e) => { if (read(e.target.value) !== undefined) e.target.value = format(target[field]); } });
}
function editor(doc, i) {
  const item = state.docs[doc].items[i], design = doc === "design";
  const output = el("output"), equation = el("div", { className: "equation" });
  for (const t of termsOf(item)) {
    if (!FIELDS[t]) { equation.append(el("i", {}, t)); continue; }
    const [name, unit] = labelOf(item, t), label = unit ? `${name}（${unit}）` : name;
    equation.append(el("label", { className: "term" }, el("span", {}, label), figure(item, t, label, edited, t === "area2_m2" ? { placeholder: "1と同じ" } : {})));
  }
  equation.append(el("span", { className: "result" }, el("i", {}, "＝"), output));

  const text = (field, label, commit = "oninput") => el("label", { className: "field" }, el("span", {}, label), el("input", { value: item[field], autocomplete: "off", [commit]: (e) => { item[field] = e.target.value; edited(); renderTakeoff(); } }));
  const method = el("select", { onchange: (e) => { item.method = e.target.value; edited(); renderTakeoff(); takeoff.refresh(); takeoff.pane.tr.querySelector("[data-method]").focus(); }, "data-method": "" },
    ...Object.entries(METHODS).map(([value, [label]]) => el("option", { value, selected: value === item.method }, label)));
  const targets = design ? state.docs.design.table : state.docs.design?.items || [];
  const link = targets.length ? el("select", { onchange: (e) => { item.link = e.target.value; edited(); } }, el("option", { value: "" }, "対応なし"), ...targets.map((t) => el("option", { value: t.id, selected: t.id === item.link }, nameOf(t)))) : null;
  const price = figure(item, "unit_price", "単価（円）", () => { setPrice(doc, item, item.unit_price); edited(); }, {}, comma);
  const choose = el("select", { onchange: (e) => {
    const p = prices.find((x) => x.code === e.target.value), unit = state.calc?.lines[doc][i]?.unit;
    e.target.value = "";
    if (!p) return;
    if (p.unit !== unit) return toast(`単位が違います（単価表は${unitText(p.unit)}、この行は${unitText(unit || "未定")}）。計算方法を確認してください。`);
    setPrice(doc, item, p.price); item.price_code = p.code; price.value = comma(p.price); edited(); toast(`単価を${yen(p.price)}円にしました。`);
  } }, el("option", { value: "" }, "単価表から選ぶ"), ...prices.map((p) => el("option", { value: p.code }, `${p.name} ${p.spec}　${yen(p.price)}円/${unitText(p.unit)}`)));
  const field = (label, control) => control && el("label", { className: "field" }, el("span", {}, label), control);
  const more = el("details", { className: "more", open: state.more, ontoggle: (e) => { state.more = e.target.open; } }, el("summary", {}, "名称・計算方法・単価を直す"),
    el("div", { className: "more-body" }, text("name", "名称"), text("spec", "規格"), text("category", "工種", "onchange"), field("計算方法", method),
      ["stated", "count"].includes(item.method) && text("unit", "単位"), field(design ? "対応する数量表の行" : "対応する設計図の項目", link), field("単価（円）", price), field("単価表", choose)));

  const confirm = button("", () => confirmRow(doc, item), "btn"), undo = button("確認を取り消す", () => { item.checked = false; edited(); renderTakeoff(); }, "link");
  const nodes = [equation, facts([
    ["根拠", line(item.evidence || (item.page ? "記載なし" : "手入力の行です"), lookButton(doc, item, citeOf(doc, i))), item.evidence && !item.bbox?.length ? line(el("span", { className: "warn" }, "図面上の位置は特定できませんでした。ページだけを表示します。")) : null],
    item.note && ["確認点", el("span", { className: item.checked ? "" : "warn" }, item.note)],
    item.confidence !== "high" && ["読み取り", `確度 ${CONF[item.confidence]}`],
  ]), more, el("div", { className: "actions" }, confirm, el("span", { className: "hint keys" }, "Ctrl＋Enterでも進めます"), undo, button("行を削除", () => removeRow(doc, item), "link danger"))];
  equation.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing || e.ctrlKey || e.metaKey) return;
    e.preventDefault(); const inputs = [...equation.querySelectorAll("input")], next = inputs[inputs.indexOf(e.target) + 1];
    if (next) next.select(); else confirm.focus();
  });
  const update = () => {
    const lack = missing(item), amount = amountOf(doc, i);
    output.replaceChildren(...(lack ? [el("span", { className: "none" }, "未確定")] : amount || ["…"]));
    equation.querySelectorAll("input").forEach((x) => x.classList.toggle("need", item[x.dataset.field] == null && x.dataset.field !== "area2_m2"));
    price.classList.toggle("need", item.unit_price == null);
    confirm.textContent = item.checked ? "次の要確認へ" : "確認済みにして次へ";
    confirm.classList.toggle("primary", isOpen(item) && !lack); confirm.disabled = lack || (item.checked && nextOpen(doc, i) < 0);
    confirm.title = lack ? "足りない値を入れると、確認済みにできます" : ""; undo.hidden = !item.checked;
  };
  return { nodes, update };
}
function confirmRow(doc, item) {
  const items = state.docs[doc].items, i = items.indexOf(item);
  if (i < 0 || missing(item)) return toast("足りない値を入れると、確認済みにできます。");
  item.checked = true; edited();
  const next = nextOpen(doc, i);
  if (next >= 0) { takeoff.show(keyOf(doc, next), { focus: true }); renderTakeoff(); return say(`確認済みにしました。残り${countOpen(doc)}行です。`); }
  takeoff.hide(); renderTakeoff();
  if (!state.only.takeoff) toast(`${DOCS[doc]}の要確認はすべて終わりました。`, afterReview());
  say(`${DOCS[doc]}の要確認はすべて終わりました。`); celebrate();
  (takeoff.body.querySelector(".empty .btn") || $("toastAction")).focus();
}
/** 確認を終えたことを、紙吹雪で知らせる。 */
function celebrate() {
  if (calm.matches || !document.body.animate) return;
  const colors = ["#1646d8", "#ffd21f", "#ff6238", "#00a673", "#ff8fb1", "#59c8ff"], box = el("div", { className: "confetti", "aria-hidden": "true" });
  for (let i = 0; i < 90; i++) {
    const x = Math.random() * 100, bit = el("i", { style: `left:${x}%;background:${colors[i % 6]};width:${7 + i % 5}px;height:${12 + i % 7}px` });
    box.append(bit);
    bit.animate([{ transform: "translateY(-6vh) rotate(0)" }, { transform: `translate(${(Math.random() - .5) * 220}px, 106vh) rotate(${(Math.random() - .5) * 1400}deg)` }], { duration: 1700 + Math.random() * 1500, delay: Math.random() * 450, easing: "cubic-bezier(.3,.1,.7,1)", fill: "both" });
  }
  document.body.append(box); setTimeout(() => box.remove(), 3800);
}
takeoff.body.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && takeoff.key != null) { e.preventDefault(); confirmRow(state.doc, state.docs[state.doc].items[indexOf(takeoff.key)]); }
});
function removeRow(doc, item) {
  const items = state.docs[doc].items, i = items.indexOf(item);
  items.splice(i, 1); edited(); takeoff.hide(); renderTakeoff();
  const near = Math.min(i, items.length - 1);
  if (near >= 0 && takeoff.keys.includes(keyOf(doc, near))) takeoff.show(keyOf(doc, near), { focus: true });
  toast(`「${item.name || "名称未入力"}」を削除しました。`, ["元に戻す", () => { items.splice(i, 0, item); edited(); goItem(doc, i); }]);
}
/** 単価は、設計図と施工図で対応する行にも同じ値を入れる（比較の金額がずれないように）。 */
function setPrice(doc, item, value) {
  item.unit_price = value;
  for (const x of state.docs[doc === "design" ? "construction" : "design"]?.items || []) if (doc === "design" ? x.link === item.id : x.id === item.link) x.unit_price = value;
}
$("addRow").addEventListener("click", () => {
  const items = state.docs[state.doc].items, at = takeoff.key == null ? items.length : indexOf(takeoff.key) + 1;
  items.splice(at, 0, { id: `n${++state.added}`, link: "", category: items[at - 1]?.category || "", name: "", spec: "", method: "volume", length_m: null, width_m: null, height_m: null, area1_m2: null, area2_m2: null,
    count: 1, unit_mass_kg_m: null, stated_quantity: null, unit: "", price_code: "", unit_price: null, page: null, evidence: "", bbox: null, confidence: "high", note: "", checked: true });
  state.more = true; edited(); goItem(state.doc, at);
  takeoff.pane.tr.querySelector(".more input").focus();
});

/* ---------- 計算（サーバー側の1か所だけで行う） ---------- */
let timer, version = 0;
function recalc() { clearTimeout(timer); timer = setTimeout(runCalc, 150); }
function edited() { state.dirty = true; recalc(); }
const payload = () => ({ title: $("drawingTitle").textContent, ...state.docs, basis: state.basis, rates: state.rates, actual: state.actual, links: state.links });
async function runCalc() {
  const mine = ++version;
  try {
    const calc = await (await post("api/evaluate", payload())).json();
    if (mine !== version) return;
    state.calc = calc;
    showTotal(Number(calc.totals.total));
    renderTakeoff(); renderCost(); renderCompare(); renderSpec(); renderActual(); renderCounts();
  } catch (err) {
    if (mine !== version) return;
    clearInterval(rolling); shownTotal = null; $("grand").textContent = "計算できません"; toast(explain(err));
  }
}
let rolling, shownTotal = null;
/** 合計が変わったことに気づけるよう、短い間だけ数字を動かす。 */
function showTotal(value) {
  const from = shownTotal, began = Date.now(), put = (v) => { $("grand").textContent = `${yen(Math.round(v))}円`; };
  clearInterval(rolling); shownTotal = value;
  if (from == null || from === value || calm.matches || document.hidden) return put(value);
  $("grand").classList.remove("flash"); void $("grand").offsetWidth; $("grand").classList.add("flash");
  rolling = setInterval(() => { const t = Math.min(1, (Date.now() - began) / 350); put(from + (value - from) * (1 - (1 - t) ** 3)); if (t === 1) clearInterval(rolling); }, 25);
}
addEventListener("beforeunload", (e) => { if (state.dirty) e.preventDefault(); });  // 直した内容は画面にしか残っていない
$("basis").addEventListener("change", (e) => { state.basis = e.target.value; state.undo = null; recalc(); });

function renderCounts() {
  const c = state.calc, docs = Object.keys(state.docs);
  const list = docs.map((d) => { const all = state.docs[d].items.filter((x) => x.confidence !== "high" || missing(x)).length, n = countOpen(d); return [docs.length > 1 ? DOCS[d] : "読み取り", "要確認", n, "行", "check", () => reviewDoc(d), all ? 1 - n / all : 1]; });
  if (c.compare) list.push(c.compare.has_construction ? ["設計図と施工図", "図面差分", c.compare.different, "件", "diff", () => goCompare()] : ["設計図", "数量表との差", c.compare.different, "件", "diff", () => goCompare()]);
  list.push(["仕様書など", "基準外", c.spec.ng, "件", "bad", () => goSpec("ng")]);
  if (c.spec.unknown) list.push(["仕様書など", "値の記載なし", c.spec.unknown, "件", "check", () => goSpec("unknown")]);
  const focused = [...$("counts").querySelectorAll("button")].indexOf(document.activeElement);
  $("counts").replaceChildren(...list.map(([where, label, n, unit, tone, act, done]) => el("li", {}, el("button", { type: "button", className: n ? tone : "zero", onclick: act },
    el("span", {}, where), el("strong", {}, label), el("em", {}, el("b", {}, String(n)), unit), done == null ? null : el("i", { className: "meter", style: `--done:${Math.round(done * 100)}%`, title: `${Math.round(done * 100)}%確認済み` })))));
  if (focused >= 0) $("counts").querySelectorAll("button")[focused]?.focus();
  const out = [c.incomplete && button(`数量未確定 ${c.incomplete}行`, () => { reviewDoc(c.basis); const i = state.docs[c.basis].items.findIndex(missing); if (i >= 0) takeoff.show(keyOf(c.basis, i), { focus: true }); }, "link danger"),
    c.unpriced && button(`単価未設定 ${c.unpriced}件`, () => { selectTab("Cost"); $("costTable").querySelector("input.need")?.focus(); }, "link danger")].filter(Boolean);
  $("excluded").replaceChildren(...out, ...(out.length ? ["は合計に含みません"] : []));
  $("excel").classList.toggle("primary", !docs.some(countOpen) && !out.length);
}

/* ---------- 図面の比較 ---------- */
/** 施工図の行が、対応する設計図の行と違うか。 */
const differs = (c) => { const d = state.docs.design.items.find((x) => x.id === c.link); return !d || formula(d).textContent !== formula(c).textContent || d.spec !== c.spec; };
const itemLines = (doc, list) => list.map((n) => {
  const x = state.docs[doc].items[n];
  return line(el("p", {}, el("span", { className: doc === "construction" && differs(x) ? "warn" : "" }, el("b", {}, x.name), "　", formula(x), " ＝ ", ...(amountOf(doc, n) || ["未確定"]))), lookButton(doc, x, citeOf(doc, n)), button("直す", () => goItem(doc, n), "btn", { "aria-label": `${DOCS[doc]}の${x.name}を直す` }));
});
const compareKey = (r) => r.table_id || (r.design_items.length ? `d${state.docs.design.items[r.design_items[0]].id}` : `c${state.docs.construction.items[r.construction_items[0]].id}`);
const compareRow = (key) => state.calc.compare.rows.find((r) => compareKey(r) === key);
const tableOf = (r) => state.docs.design.table.find((t) => t.id === r.table_id);
const compare = makeList("compareTable", {
  detail: (key) => {
    const r = compareRow(key), t = tableOf(r);
    return { nodes: [facts([
      (r.changes.length || r.price_check) && ["変わった点", ...r.changes.map((x) => line(x)), r.price_check ? line(el("span", { className: "warn" }, "規格が変わっています。単価の見直しが必要か確認してください。")) : null],
      t && ["数量表", line(el("p", {}, el("b", {}, t.name), `　${qty(t.quantity, r.unit)} ${unitText(t.unit)}`), lookButton("design", t, [`数量表：${nameOf(t)}`, `${qty(t.quantity, r.unit)} ${unitText(t.unit)}`]))],
      ["設計図", ...(r.design_items.length ? itemLines("design", r.design_items) : ["対応する行はありません"])],
      state.calc.compare.has_construction && ["施工図", ...(r.construction_items.length ? itemLines("construction", r.construction_items) : ["対応する行はありません"])],
    ])] };
  },
  onshow: (key) => {
    const r = compareRow(key), changed = r.construction_items.find((n) => differs(state.docs.construction.items[n]));
    const [doc, n] = r.construction_items.length ? ["construction", changed ?? r.construction_items[0]] : ["design", r.design_items[0]];
    point(doc, n == null ? tableOf(r) : state.docs[doc].items[n], n == null ? [r.name] : citeOf(doc, n));
  },
  onhide: () => point(state.view.doc, null),
});
function renderCompare() {
  const c = state.calc.compare;
  $("compareFilter").hidden = !c;
  if (!c) { $("compareNote").textContent = ""; return compare.render([], ["設計図を入れると、数量表や施工図と比べられます。"]); }
  seg("compareFilter", [["違いのある行", c.different, state.only.compare, () => { state.only.compare = true; renderCompare(); }], ["すべて", c.rows.length, !state.only.compare, () => { state.only.compare = false; renderCompare(); }]]);
  $("compareNote").textContent = (c.has_construction ? `直接工事費への影響 ${signed(c.amount)}円` : "施工図がないため、数量表と設計図の計算だけを比べています。") + (c.amount_unknown ? `（計算できない${c.amount_unknown}件を除く）` : "");
  const value = (v, unit) => [v == null ? "–" : qty(v, unit)];
  compare.render(c.rows.filter((r) => !state.only.compare || r.flags[0] !== "same" || compareKey(r) === compare.key).map((r) => ({
    key: compareKey(r),
    main: [el("b", {}, r.name), el("span", { className: "side" }, r.spec), ...r.flags.map((f) => tag(FLAGS[f]))],
    cells: [value(r.table, r.unit), value(r.design, r.unit), value(r.construction, r.unit),
      r.diff == null ? ["–"] : [r.flags[0] === "added" ? qty(r.diff, r.unit) : signed(r.diff, (x) => qty(x, r.unit)), unitOf(r.unit), r.pct == null || !Number(r.pct) ? null : el("small", {}, `${signed(r.pct)}%`)],
      [r.amount == null ? "–" : `${signed(r.amount)}円`]],
  })), ["違いはありません。"]);
  if (compare.key != null && !compare.pane.tr.contains(document.activeElement)) compare.refresh();
}
function goCompare() { selectTab("Compare"); state.only.compare = true; renderCompare(); if (compare.keys.length) compare.show(compare.keys[0], { focus: true }); }

/* ---------- 仕様書チェック ---------- */
const topicOf = (rule) => rule.topic.replace("（1/nのn）", "");
const showValue = (rule, v) => (rule.unit === "1/n" ? `1/${plain(v)}` : `${plain(v)}${/^[%‰]$/.test(rule.unit) ? "" : " "}${rule.unit}`);
const specKey = (r) => `${r.rule.id}:${r.design?.index ?? ""}:${r.construction?.index ?? ""}`;
const specRow = (key) => state.calc.spec.rows.find((r) => specKey(r) === key);
const spec = makeList("specTable", {
  detail: (key) => {
    const r = specRow(key), marks = [];
    const rows = Object.keys(DOCS).filter((d) => r[d]).map((d) => {
      const s = state.docs[d].spec_values[r[d].index], label = `${DOCS[d]}の${topicOf(r.rule)}`, mark = el("span"), input = figure(s, "value", label, edited, { placeholder: "なし" });
      marks.push(() => { const now = specRow(key)?.[d].result; mark.replaceChildren(tag(RESULTS[now])); input.classList.toggle("need", now === "ng"); });
      return [DOCS[d], line(r.rule.unit === "1/n" ? "1/" : null, input, r.rule.unit === "1/n" ? null : r.rule.unit, mark), line(s.evidence || s.note || "図面に記載がありません", lookButton(d, s, [`${topicOf(r.rule)}　${s.place}`, s.evidence]))];
    });
    return { nodes: [facts([["条件", r.rule.condition], ...rows, ["出典", el("a", { href: r.rule.url, target: "_blank", rel: "noopener" }, `${r.rule.source} ${r.rule.clause}`)]])], update: () => marks.forEach((f) => f()) };
  },
  onshow: (key) => {
    const r = specRow(key), found = Object.keys(DOCS).filter((d) => r[d]), d = found.filter((x) => r[x].result !== "ok").pop() || found.at(-1), s = state.docs[d].spec_values[r[d].index];
    point(d, s, [`${topicOf(r.rule)}　${s.place}`, s.evidence]);
  },
  onhide: () => point(state.view.doc, null),
});
function renderSpec() {
  spec.render(state.calc.spec.rows.map((r) => {
    const cell = (d) => { const v = r[d]; return [!v ? "–" : v.value == null ? "記載なし" : el("span", { className: v.result === "ng" ? "none" : "" }, showValue(r.rule, v.value))]; };
    return { key: specKey(r), main: [el("b", {}, topicOf(r.rule)), el("span", { className: "side" }, r.place)],
      cells: [[r.rule.unit === "1/n" ? `${showValue(r.rule, r.rule.value)}以上の勾配` : `${showValue(r.rule, r.rule.value)}${r.rule.limit}`], cell("design"), cell("construction"),
        [tag(RESULTS[r.result]), r.different ? el("small", {}, "図面間で違う") : null]] };
  }), ["登録済みの基準に当てはまる記載は見つかりませんでした。"]);
}
function goSpec(result) { selectTab("Spec"); const r = state.calc.spec.rows.find((x) => x.result === result) || state.calc.spec.rows[0]; if (r) spec.show(specKey(r), { focus: true }); }

/* ---------- 内訳と金額 ---------- */
function renderCost() {
  const { breakdown, totals: t, basis } = state.calc, body = $("costTable").tBodies[0], signature = JSON.stringify([basis, ...breakdown.map((g) => [g.category, g.name, g.spec, g.unit])]);
  const amount = (g) => (g.amount == null ? [el("span", { className: "none" }, "未設定")] : [yen(g.amount)]);
  if (body.dataset.signature !== signature || !body.rows.length) {
    const rows = []; let group;
    breakdown.forEach((g, i) => {
      if (g.category !== group) { group = g.category; rows.push(el("tr", { className: "group" }, el("th", { colSpan: 4, scope: "rowgroup" }, group || "工種の記載なし"))); }
      const target = { price: g.unit_price };
      rows.push(el("tr", { className: "item", "data-i": i, style: "cursor:auto" }, el("td", {}, el("b", {}, g.name), el("small", {}, g.spec)), el("td", { className: "num", "data-l": "数量" }),
        el("td", { className: "cell-input", "data-l": "単価（円）" }, figure(target, "price", `${g.name}の単価（円）`, () => {
          const now = state.calc.breakdown[i];
          for (const n of now.items) setPrice(basis, state.docs[basis].items[n], target.price);
          edited(); takeoff.refresh();
        }, { placeholder: "未設定" }, comma)), el("td", { className: "num", "data-l": "金額（円）" })));
    });
    body.replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colSpan: 4, className: "empty" }, "数量が決まった項目がありません。"))]));
    body.dataset.signature = signature;
  }
  breakdown.forEach((g, i) => {
    const tr = body.querySelector(`[data-i="${i}"]`), input = tr.querySelector("input");
    tr.cells[1].replaceChildren(qty(g.quantity, g.unit), unitOf(g.unit)); tr.cells[3].replaceChildren(...amount(g));
    input.classList.toggle("need", g.unit_price == null); if (input !== document.activeElement) input.value = comma(g.unit_price);
  });
  renderCostChart();
  const rows = [["直接工事費", null, t.direct], ["共通仮設費", "temporary", t.temporary], ["現場管理費", "site", t.site], ["一般管理費等", "general", t.general],
    ["工事価格（税抜）", null, t.price, true], ["消費税", "tax", t.tax], ["合計（税込）", null, t.total, true]], sum = $("totals").tBodies[0];
  if (!sum.rows.length) sum.append(...rows.map(([name, rate, , strong]) => el("tr", { className: strong ? "strong" : "" }, el("td", {}, name), el("td", {}, ...(rate ? [rateInput(rate, name), " %"] : [])), el("td"))));
  rows.forEach(([, , value], i) => { sum.rows[i].cells[2].textContent = `${yen(value)}円`; });
}
/** 横棒グラフ。値はすべて棒の右に書き、棒の長さは最大値を基準にする。 */
function bars(id, rows) {
  const most = Math.max(...rows.map((r) => Math.abs(r.value)), 1);
  $(id).replaceChildren(...rows.map((r) => el("li", {}, el("span", {}, r.act ? button(r.name, r.act, "link") : r.name),
    el("i", { className: `bar-track ${r.value < 0 ? "minus" : ""}`, title: r.note || "" }, el("i", { style: `width:${Math.max(0.4, Math.abs(r.value) / most * 100)}%;${r.color ? `background:${r.color}` : ""}` })), el("b", {}, `${yen(r.value)}円`, r.share ? el("small", {}, r.share) : null))));
}
function renderCostChart() {
  const sums = new Map(), { breakdown, totals } = state.calc;
  for (const g of breakdown) if (g.amount != null) sums.set(g.category, (sums.get(g.category) || 0) + Number(g.amount));
  const total = Number(totals.direct), jump = (name) => () => { const th = [...$("costTable").querySelectorAll(".group th")].find((x) => x.textContent === (name || "工種の記載なし")); th?.scrollIntoView({ block: "center", behavior: calm.matches ? "auto" : "smooth" }); };
  $("costChart").closest(".chart").hidden = !sums.size;
  bars("costChart", [...sums].sort((a, b) => b[1] - a[1]).map(([name, value]) => ({ name: name || "工種の記載なし", value, act: jump(name), share: total ? `${(value / total * 100).toFixed(1)}%` : "", note: `${name || "工種の記載なし"}：直接工事費の${total ? (value / total * 100).toFixed(1) : 0}%` })));
}
function rateInput(rate, name) {
  const input = figure(state.rates, rate, `${name}の率（%）`, () => {
    const v = Number(state.rates[rate] ?? 0), bad = v < 0 || v > 100;
    if (bad) input.setAttribute("aria-invalid", "true");
    state.rates[rate] = bad ? 0 : state.rates[rate] ?? 0; edited();
  });
  return input;
}

/* ---------- 見積の照査 ---------- */
function renderActual() {
  const r = state.calc.actual;
  $("actualBody").hidden = $("apply").hidden = !r; $("undo").hidden = !state.undo;
  $("actualPick").textContent = r ? "別の見積書を選ぶ" : "見積書を選ぶ（Excel・CSV）"; $("actualPick").classList.toggle("primary", !r);
  if (!r) { $("verdict").textContent = "実際の見積書を入れると、概算との差を項目ごとに確認できます。「名称」「数量」「単位」「単価」「金額」の見出しがある表を使ってください。"; return; }
  const byId = Object.fromEntries(state.actual.map((a) => [a.id, a])), price = r.totals.find((t) => t.kind === "price");
  $("verdict").textContent = price.pct == null ? "" : Number(price.diff) === 0 ? "概算は実際の見積と一致しています。" : `概算は実際の見積より${yen(Math.abs(price.diff))}円（${Math.abs(price.pct)}%）${Number(price.diff) > 0 ? "高い" : "低い"}です（税抜）。`;
  bars("actualChart", [{ name: "概算", value: Number(price.estimate) }, { name: "実際の見積", value: Number(price.actual), color: "#ff8a1f" }]);
  $("actualTotals").tBodies[0].replaceChildren(...r.totals.map((t) => el("tr", { className: t.kind === "price" ? "strong" : "" }, el("td", {}, t.label), el("td", {}, `${yen(t.estimate)}円`),
    el("td", {}, t.actual == null ? "記載なし" : `${yen(t.actual)}円`), el("td", {}, t.diff == null ? "–" : `${signed(t.diff)}円`, t.pct == null ? null : el("small", {}, `${signed(t.pct)}%`)))));
  const pair = (label, a, b, format = yen) => el("td", { className: "num", "data-l": label }, a == null ? "–" : format(a), el("small", {}, b == null ? "–" : format(b)));
  $("actualTable").tBodies[0].replaceChildren(...r.rows.map((x) => {
    const a = byId[x.id];
    return el("tr", { className: "item", style: "cursor:auto" }, el("td", {}, el("b", {}, nameOf(a)), el("small", { className: x.groups.length ? "" : "none" }, x.reasons.join("、") || "差はほとんどありません")),
      pair(`数量（${unitText(a.unit)}）`, a.quantity, x.quantity, (v) => `${qty(v, a.unit)} ${unitText(a.unit)}`), pair("単価", a.unit_price, x.unit_price), pair("金額", a.amount, x.amount),
      el("td", { className: "num", "data-l": "差" }, x.diff == null ? "–" : signed(x.diff), x.pct == null ? null : el("small", {}, `${signed(x.pct)}%`)));
  }));
  $("linkSummary").textContent = "対応づけを確認・修正する" + (r.unmatched ? `（対応が見つからない概算の項目が${r.unmatched}件）` : "");
  if (r.unmatched) $("linkBox").open = true;
  const options = state.actual.filter((a) => a.kind === "item"), focused = document.activeElement?.dataset?.link;
  $("linkTable").tBodies[0].replaceChildren(...state.calc.breakdown.map((g, i) => el("tr", {}, el("td", {}, el("b", {}, g.name), el("small", {}, g.spec)),
    el("td", {}, el("select", { "aria-label": `${g.name}に対応する項目`, "data-link": i, className: r.assigned[i] ? "" : "need", onchange: (e) => { state.links[r.keys[i]] = e.target.value; edited(); } },
      el("option", { value: "" }, "対応なし"), ...options.map((a) => el("option", { value: a.id, selected: a.id === r.assigned[i] }, `${nameOf(a)}（${unitText(a.unit)}）`)))))));
  if (focused != null) $("linkTable").querySelector(`[data-link="${focused}"]`)?.focus();
}
$("actualFile").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const body = new FormData(); body.append("file", file);
  try {
    state.actual = await (await api("api/actual", { method: "POST", body })).json();
    Object.assign(state, { links: {}, undo: null }); edited();
    toast(`${file.name}から${state.actual.filter((a) => a.kind === "item").length}項目を読み込みました。`);
  } catch (err) { toast(explain(err)); }
  e.target.value = "";
});
$("apply").addEventListener("click", () => {
  const { basis, breakdown, actual } = state.calc;
  state.undo ||= { rates: { ...state.rates }, prices: Object.values(state.docs).flatMap((d) => d.items.map((i) => [i, i.unit_price])) };
  actual.keys.forEach((key, i) => { state.links[key] = actual.assigned[i]; });  // 反映後も同じ対応づけを保つ
  for (const [n, value] of Object.entries(actual.apply.prices)) for (const i of breakdown[n].items) setPrice(basis, state.docs[basis].items[i], value);
  Object.assign(state.rates, actual.apply.rates);
  afterPrices("実際の単価と経費率を反映しました。");
});
$("undo").addEventListener("click", () => {
  for (const [item, value] of state.undo.prices) item.unit_price = value;
  Object.assign(state.rates, state.undo.rates); state.undo = null;
  afterPrices("反映前の単価と経費率に戻しました。");
});
function afterPrices(message) { $("totals").tBodies[0].replaceChildren(); takeoff.refresh(); edited(); toast(message); }

/* ---------- タブと出力 ---------- */
function selectTab(name) {
  for (const n of TABS) {
    const on = n === name;
    $(`tab${n}`).setAttribute("aria-selected", String(on)); $(`tab${n}`).tabIndex = on ? 0 : -1;
    $(n.toLowerCase()).hidden = !on;
  }
  $(`tab${name}`).scrollIntoView({ block: "nearest", inline: "nearest" });
}
TABS.forEach((n, i) => {
  $(`tab${n}`).addEventListener("click", () => selectTab(n));
  $(`tab${n}`).addEventListener("keydown", (e) => {
    const to = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (to == null) return;
    e.preventDefault(); const next = TABS[(to + TABS.length) % TABS.length]; selectTab(next); $(`tab${next}`).focus();
  });
});
$("excel").addEventListener("click", async () => {
  $("excel").disabled = true;
  try {
    const res = await post("api/excel", payload());
    const name = decodeURIComponent(/filename\*=UTF-8''([^;]+)/.exec(res.headers.get("Content-Disposition"))?.[1] || "estimate.xlsx");
    const url = URL.createObjectURL(await res.blob()), a = el("a", { href: url, download: name });
    document.body.append(a); a.click(); a.remove(); state.dirty = false;
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  } catch (err) { toast(explain(err)); }
  $("excel").disabled = false;
});

(async () => {
  try {
    const [status, list, priceList] = await Promise.all([checkServer(), ...["api/samples", "api/prices"].map(async (p) => (await api(p)).json())]);
    if (!status) throw new Error("サーバーに接続できませんでした。");
    ai = status.ai; prices = priceList; samples = list;
    $("noAi").hidden = ai; $("uploadSet").disabled = !ai;
    if (!ai) $("start").insertBefore($("sampleSection"), $("readSection"));  // すぐ使える方を先に見せる
    $("field").append(...Object.entries(status.fields).map(([value, label]) => el("option", { value }, label)));
    $("samples").append(...list.map((x, n) => el("div", { className: "poster", "data-field": x.id }, el("img", { className: "scene", src: sceneOf(x.id), alt: "" }),
      el("label", {}, el("input", { type: "radio", name: "sample", className: "sr", value: x.id, checked: !n, onchange: showSample }), el("span", {}, x.field)))));
    showSample(); noteSettings(); for (const doc of Object.keys(DOCS)) pick(doc, null);
  } catch (err) { fail("readError", explain(err)); }
})();
