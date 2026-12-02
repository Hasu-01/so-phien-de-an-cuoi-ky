"use strict";
/* Sổ Phiên — khung dashboard. Dữ liệu từ /api/* của mo_web.py (chỉ đọc). */
const $ = id => document.getElementById(id);
const SYMBOLS = ["SSI", "HPG", "FPT"];
const VIEWS = { "tong-quan": "Tổng quan", "phan-tich": "Phân tích", "canh-bao": "Cảnh báo", "xu-huong": "Xu hướng", "ket-luan": "Kết luận", "du-lieu": "Dữ liệu", "cach-doc": "Cách đọc" };
const SYMCOL = { SSI: "var(--accent)", HPG: "var(--c-bb)", FPT: "var(--c-sma)" };
const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v;
    else if (k === "style") e.style.cssText = v; else if (k.startsWith("on")) e[k] = v; else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k != null && k !== false) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
};
const svgEl = (t, a = {}) => { const e = document.createElementNS("http://www.w3.org/2000/svg", t); for (const k in a) e.setAttribute(k, a[k]); return e; };
const num = (v, d = 0) => Number.isFinite(v) ? v.toLocaleString("vi-VN", { maximumFractionDigits: d }) : "—";
const sgn = (v, d = 2, unit = "%") => !Number.isFinite(v) ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + (v !== 0 && Math.abs(v) < Math.pow(10, -d) ? "<" + num(Math.pow(10, -d), d) : num(Math.abs(v), d)) + unit;
const tone = v => !Number.isFinite(v) ? "" : v > 0 ? "up" : v < 0 ? "down" : "flat";
const arrow = t => t === "up" ? "▲ " : t === "down" ? "▼ " : "";
const dmy = d => d ? d.slice(8, 10) + "/" + d.slice(5, 7) + "/" + d.slice(0, 4) : "";
const dm = d => d ? d.slice(8, 10) + "/" + d.slice(5, 7) : "";
const short = v => !Number.isFinite(v) ? "—" : v >= 1e6 ? num(v / 1e6, 2) + " tr" : v >= 1e3 ? num(v / 1e3, 1) + " N" : num(v);
const WD = { "Thứ Hai": "T2", "Thứ Ba": "T3", "Thứ Tư": "T4", "Thứ Năm": "T5", "Thứ Sáu": "T6", "Thứ Bảy": "T7", "Chủ nhật": "CN" };
const COV = { full: "Đủ sổ lệnh", partial: "Sổ lệnh một phần", none: "Chỉ có nến" };
const phaseOf = m => m < "09:15" ? "ato" : m < "11:30" ? "sang" : m < "13:00" ? "nghi" : m < "14:30" ? "chieu" : m < "14:45" ? "atc" : "dong";
const PHASE = { ato: "Khớp lệnh mở cửa · ATO", sang: "Khớp liên tục · phiên sáng", chieu: "Khớp liên tục · phiên chiều", atc: "Khớp lệnh đóng cửa · ATC", dong: "Nến khớp đóng cửa 14:45" };

const state = { mode: "gia", sim: { side: "mua", qty: 100000 }, cbFilter: "all", tr: null, xhMetric: "spread", view: "tong-quan", ov: null, day: "", symbol: "SSI", s: null, minute: "", hover: null, studies: new Set(), ind: null, follow: true, sig: "", dx: null };
let chart;

const STATIC = window.SP_STATIC || null;
function staticPath(path) {
  const u = new URL(path, "http://x"), q = u.searchParams;
  if (u.pathname === "/api/tong-quan") return `./data/tong-quan/${q.get("day") || "mac-dinh"}.json`;
  if (u.pathname === "/api/phien") return `./data/phien/${q.get("day")}_${q.get("symbol")}.json`;
  if (u.pathname === "/api/xu-huong") return "./data/xu-huong.json";
  if (u.pathname === "/api/chan-doan") return "./data/chan-doan.json";
  throw new Error("Bản tĩnh không có " + u.pathname);
}
async function api(path) {
  if (STATIC) path = staticPath(path);
  const r = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(15000) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || "HTTP " + r.status);
  return j;
}

/* ---------------- định tuyến: #/phan-tich/2026-11-26/SSI/10:30 */
function readHash() {
  const parts = decodeURIComponent(location.hash.replace(/^#\/?/, "")).split("/").filter(Boolean);
  if (parts[0] in VIEWS) state.view = parts.shift();
  const [d, s, m] = parts;
  if (/^\d{4}-\d\d-\d\d$/.test(d || "")) state.day = d;
  if (SYMBOLS.includes(s)) state.symbol = s;
  if (/^\d\d:\d\d$/.test(m || "")) { state.minute = m; state.follow = false; }
}
function writeHash() {
  const h = "#/" + [state.view, state.day, state.symbol, state.follow ? "" : state.minute].filter(Boolean).join("/");
  if (location.hash !== h) history.replaceState(null, "", h);
}
function showView(v) {
  state.view = v in VIEWS ? v : "tong-quan";
  document.querySelectorAll(".view").forEach(s => s.classList.toggle("on", s.dataset.view === state.view));
  document.querySelectorAll("#nav a").forEach(a => a.dataset.view === state.view ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  $("viewLabel").textContent = VIEWS[state.view];
  if (state.view === "phan-tich") requestAnimationFrame(() => chart.draw());
  if (state.view === "du-lieu") renderData();
  if (state.view === "canh-bao" && state.s) renderAlerts();
  if (state.view === "xu-huong") loadTrends();
  if (state.view === "phan-tich" && state.s) requestAnimationFrame(() => renderSim(state.minute));
  writeHash();
}

/* ---------------- tải dữ liệu */
async function loadOverview(day = state.day) {
  const ov = await api("/api/tong-quan?" + new URLSearchParams({ day }));
  state.ov = ov; state.day = ov.day;
  renderTop(); renderOverview();
}
async function loadSession(keepMinute = false) {
  if (!state.day) return;
  const s = await api("/api/phien?" + new URLSearchParams({ symbol: state.symbol, day: state.day }));
  state.s = s; state.ind = sessionIndicators(s.bars);
  if (!keepMinute || state.follow || !(state.minute in SoChart.INDEX)) state.minute = defaultMinute(s);
  renderSession();
  if (state.view === "du-lieu") renderData();
}
function defaultMinute(s) {
  return s.book.filter(r => r.m < "14:30").at(-1)?.m || s.bars.filter(b => b[0] < "14:30").at(-1)?.[0] || s.bars.at(-1)?.[0] || "10:00";
}
async function go({ day, symbol, minute, view, mode } = {}) {
  try {
    if (mode) state.mode = mode;
    if (symbol) state.symbol = symbol;
    if (minute) { state.minute = minute; state.follow = false; }
    if (day && day !== state.day) { state.day = day; if (!minute) state.follow = true; await loadOverview(day); }
    renderTop(); renderOverview();
    await loadSession(!!minute || !day);
    if (view) showView(view); else writeHash();
  } catch (e) { showError(e); }
}
function showError(e) {
  console.error(e);
  let box = document.querySelector(".views > .alert");
  if (!box) { box = el("div", { class: "alert", role: "alert" }); document.querySelector(".views").prepend(box); }
  box.textContent = "Chưa đọc được dữ liệu từ máy: " + e.message + ". Kiểm tra terminal đang chạy mo_web.py rồi tải lại trang.";
}

/* ---------------- thanh trên + băng giá */
function renderTop() {
  const ov = state.ov, st = ov.status;
  $("liveState").textContent = st.live ? "LIVE · " + st.text : STATIC ? "BẢN TĨNH · " + st.text.replace("Bản tĩnh · ", "") : "REPLAY · dữ liệu đã lưu";
  $("liveState").classList.toggle("live", !!st.live);
  $("footStamp").textContent = "Đọc dữ liệu lúc " + ov.generatedAt.slice(11, 19) + " · UTC+7";
  const sel = $("daySelect");
  const opts = ov.days.map(d => [d.day, `${WD[d.weekday]} ${dmy(d.day)}`]);
  const sig = JSON.stringify(opts);
  if (sel.dataset.sig !== sig) { sel.replaceChildren(...opts.map(([v, t]) => new Option(t, v))); sel.dataset.sig = sig; }
  sel.value = state.day;
  const cur = ov.days.find(d => d.day === state.day);
  const cov = cur ? Model.coverage(cur) : "none";
  $("dayCov").className = "tag " + (cov === "full" ? "info" : cov === "partial" ? "warn" : "");
  $("dayCov").textContent = cur ? (cov === "partial" ? "Sổ lệnh từ " + (cur.symbols[state.symbol].bookFirst || "—") : COV[cov]) : "";
  $("symSwitch").replaceChildren(...SYMBOLS.map(s => el("button", { role: "tab", type: "button", "aria-selected": String(s === state.symbol), text: s, onclick: () => go({ symbol: s }) })));
  $("tape").replaceChildren(...ov.board.map(r => {
    const mc = mainChg(r), main = mc.v, t = tone(main);
    const b = el("button", { class: "tick", type: "button", "aria-pressed": String(r.symbol === state.symbol), "aria-label": "Chọn " + r.symbol, onclick: () => go({ symbol: r.symbol }) },
      el("span", { class: "sym", text: r.symbol }), el("span", { class: "px " + t, text: num(r.close) }),
      r.spark ? spark(r, "mini", 160, 36, false) : el("span"),
      el("span", { class: "meta" }, el("span", { class: "chg " + t, text: arrow(t) + sgn(main) }), " ", el("span", { class: "mt" }, r.close == null ? "chưa có nến" : `${mc.short} · KL ${short(r.volume)}`)));
    return b;
  }));
}
const Model = { coverage(item) {
  const best = Math.max(...Object.values(item.symbols).map(v => v.book));
  if (!best) return "none";
  const first = Object.values(item.symbols).map(v => v.bookFirst).filter(Boolean).sort()[0] || "99:99";
  return best >= 250 && first <= "09:01" ? "full" : "partial";
} };

function spark(r, cls, W, H, area = true) {
  const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, class: cls, preserveAspectRatio: "none", role: "img", "aria-label": `Giá ${r.symbol} theo phút` });
  const pts = (r.spark || []).filter(p => p[0] in SoChart.INDEX);
  if (!pts.length) return svg;
  const vals = pts.map(p => p[1]).concat(r.prevClose ? [r.prevClose] : []);
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const N = SoChart.SLOTS.length + 4, PM = SoChart.INDEX["13:00"];
  const x = m => { const i = SoChart.INDEX[m]; return (i + (i >= PM ? 4 : 0)) / N * W; };
  const y = v => 3 + (hi - v) / span * (H - 6);
  const main = mainChg(r).v;
  const col = main > 0 ? "var(--up)" : main < 0 ? "var(--down)" : "var(--ref)";
  if (r.prevClose) svg.append(svgEl("line", { x1: 0, x2: W, y1: y(r.prevClose), y2: y(r.prevClose), style: "stroke:var(--ref)", "stroke-dasharray": "3 3", "stroke-width": 1, "vector-effect": "non-scaling-stroke" }));
  let d = "", prev = null, start = null;
  const segs = [];
  for (const [m, v] of pts) {
    const i = SoChart.INDEX[m];
    if (prev === null || i !== prev + 1) { if (start) segs.push(start); start = { d: "M" + x(m).toFixed(1) + " " + y(v).toFixed(1), x0: x(m) }; }
    else start.d += "L" + x(m).toFixed(1) + " " + y(v).toFixed(1);
    start.x1 = x(m); prev = i;
  }
  segs.push(start);
  if (area) {
    const id = "g" + r.symbol + cls;
    const grad = svgEl("linearGradient", { id, x1: 0, x2: 0, y1: 0, y2: 1 });
    grad.append(svgEl("stop", { offset: "0", style: `stop-color:${col};stop-opacity:.28` }), svgEl("stop", { offset: "1", style: `stop-color:${col};stop-opacity:0` }));
    const defs = svgEl("defs"); defs.append(grad); svg.append(defs);
    for (const sg of segs) svg.append(svgEl("path", { d: sg.d + `L${sg.x1.toFixed(1)} ${H}L${sg.x0.toFixed(1)} ${H}Z`, fill: `url(#${id})` }));
  }
  for (const sg of segs) d += sg.d;
  svg.append(svgEl("path", { d, fill: "none", style: `stroke:${col}`, "stroke-width": 1.6, "vector-effect": "non-scaling-stroke", "stroke-linejoin": "round" }));
  return svg;
}

/* ---------------- TỔNG QUAN */
function meter(label, value, small, cls) { return el("div", { class: "meter" }, el("span", { class: "label", text: label }), el("b", { text: value }), small ? el("small", { class: cls || "", text: small }) : null); }
function renderOverview() {
  const ov = state.ov, d = ov.days.find(x => x.day === ov.day);
  $("ovEyebrow").textContent = "Phiên giao dịch · " + (d ? d.weekday : "");
  $("ovTitle").textContent = ov.day ? "Phiên " + dmy(ov.day) : "Chưa có dữ liệu";
  const cov = d ? Model.coverage(d) : "none";
  $("ovSub").textContent = d ? `${COV[cov]}. ${Object.values(d.symbols)[0].bars} nến 1 phút mỗi mã` + (cov !== "none" ? `; sổ lệnh ${Math.max(...Object.values(d.symbols).map(v => v.book))} phút, bắt đầu ${Object.values(d.symbols).map(v => v.bookFirst).filter(Boolean).sort()[0]}.` : "; bộ thu realtime không chạy ngày này.") : "";
  const tot = ov.board.reduce((a, r) => a + (r.volume || 0), 0);
  $("ovMeter").replaceChildren(...(ov.market ? [meter("VN-Index", num(ov.market.close, 2), sgn(ov.market.chg), tone(ov.market.chg))] : []), meter("Tổng KL 3 mã", short(tot), "cp"), meter("Phiên đã lưu", String(ov.days.length), `+${ov.holidays.length} ngày nghỉ`), meter("Độ phủ sổ lệnh", d ? `${Math.round(Math.max(...Object.values(d.symbols).map(v => v.book)) / 255 * 100)}%` : "—", "phút có ảnh"));
  const icon = { move: "±", volume: "KL", spread: "bp", market: "VN" };
  $("highlights").replaceChildren(...(ov.highlights.length ? ov.highlights : [{ text: "Chưa đủ dữ liệu để so sánh ba mã.", kind: "move" }]).map(h => {
    const r = ov.board.find(b => b.symbol === h.symbol);
    const t = h.kind === "move" && r ? tone(mainChg(r).v) : h.kind === "market" && ov.market ? tone(ov.market.chg) : "";
    const [head, ...rest] = h.text.split(" ");
    return el("li", {}, el("span", { class: "ic " + t, text: icon[h.kind] || "•" }), el("p", {}, el("b", { text: head }), " " + rest.join(" ")));
  }));
  const items = [...ov.days.map(x => ({ ...x, kind: "day" })), ...ov.holidays.map(h => ({ day: h, kind: "holiday" }))].sort((a, b) => b.day.localeCompare(a.day));
  $("days").replaceChildren(...items.map(x => x.kind === "holiday"
    ? el("div", { class: "day holiday", title: "Ngày nghỉ giao dịch (realtime/ngay_nghi.txt)" }, el("small", { text: "Nghỉ" }), el("b", { text: dm(x.day) }), el("span", { class: "cov" }))
    : el("button", { class: "day", type: "button", role: "option", "aria-selected": String(x.day === state.day), title: `${x.weekday} ${dmy(x.day)} · ${COV[Model.coverage(x)]}`, onclick: () => go({ day: x.day }) },
      el("small", { text: WD[x.weekday] }), el("b", { text: dm(x.day) }), el("span", { class: "cov " + Model.coverage(x) }))));
  renderCards(); renderCompare();
}
function renderCards() {
  $("cards").replaceChildren(...state.ov.board.map(r => {
    const mc = mainChg(r), main = mc.v, t = tone(main);
    const card = el("button", { class: "card", type: "button", "aria-pressed": String(r.symbol === state.symbol), "aria-label": `Phân tích ${r.symbol}`, onclick: () => go({ symbol: r.symbol, view: "phan-tich" }) },
      el("div", { class: "card-top" }, el("span", { class: "sym", text: r.symbol }), el("span", { class: "cname", text: r.name })));
    if (r.close == null) { card.append(el("p", { class: "fine", text: "Chưa có nến giá trong ngày này." })); return card; }
    card.append(el("div", { class: "card-px" }, el("span", { class: "px", text: num(r.close) }), el("span", { class: "chg " + t, text: arrow(t) + sgn(main) })),
      el("p", { class: "vs fine", text: `${mc.long} · ${sgn(r.chgOpen)} so với giá mở ${r.openMinute}` + (r.ref ? ` · trần ${num(r.ceiling)} / sàn ${num(r.floor)}` : "") }),
      spark(r, "area", 320, 84, true),
      el("div", { class: "card-stats" },
        kv("Khối lượng", short(r.volume), [r.vol20Ratio ? `×${num(r.vol20Ratio, 2)} TB20` : "", r.volRatio ? `×${num(r.volRatio, 2)} TB${r.volAvgDays}` : ""].filter(Boolean).join(" · ")),
        kv("Cao / thấp", `${num(r.high)}`, `thấp ${num(r.low)}`),
        kv("Spread TV", Number.isFinite(r.spreadMedian) ? num(r.spreadMedian, 1) + " bp" : "—", Number.isFinite(r.oneTickShare) ? `${num(r.oneTickShare * 100, 0)}% phút 1 bước` : "không có sổ")));
    return card;
  }));
}
/* Mốc % chính: giá tham chiếu chính thức (nếu có) → đóng cửa phiên trước → giá mở nến đầu */
function mainChg(r) {
  if (Number.isFinite(r.chgRef)) return { v: r.chgRef, short: "vs tham chiếu", long: `so với giá tham chiếu ${num(r.ref)}` };
  if (Number.isFinite(r.chgPrev)) return { v: r.chgPrev, short: `vs đóng cửa ${dm(r.prevDay)}`, long: `so với đóng cửa ${dm(r.prevDay)} (${num(r.prevClose)})` };
  return { v: r.chgOpen, short: `vs mở ${r.openMinute || ""}`, long: `so với giá mở ${r.openMinute || ""}` };
}
const kv = (k, v, s) => el("div", { class: "kv" }, el("span", { text: k }), el("b", { text: v }), s ? el("small", { text: s }) : null);
function renderCompare() {
  const rows = state.ov.board, prev = rows.find(r => r.prevDay)?.prevDay;
  $("cmpNote").textContent = (rows.some(r => r.ref) ? "% so với giá tham chiếu chính thức" : prev ? `% so với giá đóng cửa ${dm(prev)} (nến 14:45)` : "% so với giá mở") + " · spread & lượng chờ: trung vị các phút khớp liên tục có sổ";
  const H = ["Mã", "Đóng cửa", "± tham chiếu", "± giá mở", "Cao", "Thấp", "Khối lượng", "× TB5", "Spread TV (bps)", "Phút 1 bước giá", "Mất cân bằng TV", "Sổ lệnh"];
  $("cmpTable").replaceChildren(el("thead", {}, el("tr", {}, H.map((h, i) => el("th", { class: i ? "n" : "", text: h })))),
    el("tbody", {}, rows.map(r => el("tr", {},
      el("td", {}, el("span", { class: "sym", text: r.symbol })),
      el("td", { class: "n", text: num(r.close) }),
      el("td", { class: "n " + tone(mainChg(r).v), text: sgn(mainChg(r).v), title: mainChg(r).long }),
      el("td", { class: "n " + tone(r.chgOpen), text: sgn(r.chgOpen) }),
      el("td", { class: "n", text: num(r.high) }), el("td", { class: "n", text: num(r.low) }),
      el("td", { class: "n", text: num(r.volume) }), el("td", { class: "n", text: r.volRatio ? num(r.volRatio, 2) : "—" }),
      el("td", { class: "n", text: num(r.spreadMedian, 1) }),
      el("td", { class: "n", text: Number.isFinite(r.oneTickShare) ? num(r.oneTickShare * 100, 0) + "%" : "—" }),
      el("td", { class: "n " + tone(r.imbMedian), text: Number.isFinite(r.imbMedian) ? sgn(r.imbMedian * 100, 1) : "—" }),
      el("td", { class: "n", text: r.bookMinutes ? `${r.bookCont}/225` : "—" })))));
}

/* ---------------- PHÂN TÍCH */
function renderSession() {
  const s = state.s;
  $("anTitle").textContent = `${s.symbol} · ${s.name} · ${dmy(s.day)}`;
  const sub = [`${s.bars.length} nến 1 phút`, s.book.length ? `${s.book.length} phút có sổ lệnh` : "không có sổ lệnh"];
  if (s.firstFrame && s.firstFrame > "09:01") sub.push("sổ lệnh từ " + s.firstFrame);
  $("chartSub").textContent = sub.join(" · ");
  const sel = $("minuteSelect");
  if (sel.dataset.sig !== s.day + s.symbol) {
    sel.replaceChildren(...SoChart.SLOTS.map(m => { const c = s.coverage[SoChart.INDEX[m]]; return new Option(m + (c && c[2] === "ok" ? "" : c && c[1] ? " · không sổ" : " · trống"), m); }));
    sel.dataset.sig = s.day + s.symbol;
  }
  sizeChart();
  chart.set(chartData());
  renderLegend(); renderInsight(); selectMinute(state.minute, false); renderConclusion(); renderAlerts(); renderGuideRules();
  if (state.view === "xu-huong" && state.tr) renderTrends();
}
/* ---------------- Thẻ câu hỏi: dữ liệu biểu đồ, đánh dấu và câu kết luận */
function chartData() {
  const s = state.s, q = s.quote;
  return { bars: s.bars, book: s.book, coverage: s.coverage, alerts: s.alerts, flow: s.flow || [], studies: state.studies, ind: state.ind,
    mode: state.mode, marks: insightFor(s).marks,
    prevClose: q.ref || q.prevClose, prevLabel: dm(q.prevDay), refLabel: q.ref ? "Tham chiếu" : "" };
}
const isCont = m => (m >= "09:15" && m < "11:30") || (m >= "13:00" && m < "14:30");
function insightFor(s) {
  const mode = state.mode, q = s.quote, parts = [], marks = [];
  const link = m => ({ m });
  if (mode === "gia") {
    if (!s.bars.length) return { parts: ["Chưa có nến 1 phút cho ngày này."], marks };
    const hi = s.bars.reduce((a, b) => b[2] > a[2] ? b : a), lo = s.bars.reduce((a, b) => b[3] < a[3] ? b : a);
    const cont = s.bars.filter(b => b[0] > "09:15" && b[0] < "14:30");
    const pk = cont.length ? cont.reduce((a, b) => b[5] > a[5] ? b : a) : null;
    const vols = cont.map(b => b[5]).sort((a, b) => a - b), med = vols[Math.floor((vols.length - 1) / 2)] || 0;
    const mc = mainChg(q);
    parts.push(`${s.symbol} ${q.final ? "đóng cửa" : "gần nhất"} `, { b: num(q.close) }, ` (${sgn(mc.v)} ${mc.long}). Cao nhất `, { b: num(hi[2]) }, " lúc ", link(hi[0]), ", thấp nhất ", { b: num(lo[3]) }, " lúc ", link(lo[0]), ".");
    if (pk) parts.push(" Phút khớp liên tục nhiều nhất là ", link(pk[0]), ` với ${num(pk[5])} cp` + (med ? `, gấp ${num(pk[5] / med, 1)} lần trung vị một phút.` : "."));
    marks.push({ pane: "price", m: hi[0], v: hi[2], text: "Cao " + num(hi[2]) }, { pane: "price", m: lo[0], v: lo[3], text: "Thấp " + num(lo[3]) });
    return { parts, marks };
  }
  const book = s.book.filter(r => isCont(r.m));
  if (!book.length) return { parts: [`Ngày ${dm(s.day)} không có sổ lệnh nên chưa trả lời được câu hỏi này. Xem thẻ Giá & khối lượng, hoặc chọn một phiên có sổ lệnh (18–26/11).`], marks };
  if (mode === "chi-phi") {
    const sp = book.filter(r => Number.isFinite(r.spread));
    const one = sp.filter(r => Math.abs(r.ticks - 1) < 1e-9).length;
    const wide = sp.reduce((a, b) => b.spread > a.spread ? b : a);
    const med = sp.map(r => r.spread).sort((a, b) => a - b)[Math.floor((sp.length - 1) / 2)];
    const nAl = (s.alerts || []).filter(a => a.type === "spread").length;
    parts.push("Spread chỉ cách ", { b: "1 bước giá" }, ` ở ${num(one / sp.length * 100, 0)}% số phút khớp liên tục; trung vị `, { b: num(med, 1) + " bps" },
      `, tức mua rồi bán ngay mất khoảng ${num(med / 100, 2)}% do chênh giá. Rộng nhất `, { b: num(wide.spread, 1) + " bps" }, ` (${num(wide.ticks, 0)} bước) lúc `, link(wide.m), ".",
      nAl ? ` Có ${nAl} lần spread giãn rộng kéo dài, xem trang Cảnh báo.` : " Không có lần spread giãn rộng kéo dài.");
    marks.push({ pane: "spread", m: wide.m, v: wide.spread, text: `Rộng nhất ${num(wide.spread, 1)} bps` });
    return { parts, marks };
  }
  const im = book.filter(r => Number.isFinite(r.imb));
  if (!im.length) return { parts: ["Sổ lệnh ngày này thiếu 3 mức ở một phía nên chưa tính được mất cân bằng."], marks };
  const pos = im.filter(r => r.imb > 0).length, med = im.map(r => r.imb).sort((a, b) => a - b)[Math.floor((im.length - 1) / 2)];
  const mx = im.reduce((a, b) => b.imb > a.imb ? b : a), mn = im.reduce((a, b) => b.imb < a.imb ? b : a);
  parts.push("Khối lượng chờ mua ở 3 mức đầu lớn hơn chờ bán ở ", { b: num(pos / im.length * 100, 0) + "%" }, ` số phút (trung vị ${sgn(med * 100, 1)}). Nghiêng về mua mạnh nhất lúc `, link(mx.m), ` (${sgn(mx.imb * 100, 0)}), nghiêng về bán mạnh nhất lúc `, link(mn.m), ` (${sgn(mn.imb * 100, 0)}).`);
  const fl = (s.flow || []).filter(r => isCont(r[0]));
  if (fl.length) { const b = fl.reduce((a, r) => a + r[2], 0), se = fl.reduce((a, r) => a + r[3], 0); if (b + se) parts.push(" Trong khối lượng đã khớp, mua chủ động chiếm ", { b: num(b / (b + se) * 100, 1) + "%" }, "."); }
  parts.push(" Lượng chờ có thể bị hủy ngay sau, nên đây là mô tả, không phải tín hiệu.");
  if (mx.m !== mn.m) marks.push({ pane: "imb", m: mx.m, v: mx.imb, text: "Nghiêng mua" }, { pane: "imb", m: mn.m, v: mn.imb, text: "Nghiêng bán" });
  return { parts, marks };
}
function renderInsight() {
  const s = state.s; if (!s) return;
  const { parts } = insightFor(s);
  $("insight").replaceChildren(el("span", { class: "insight-ic", "aria-hidden": "true", text: "»" }), el("p", {}, parts.map(x =>
    typeof x === "string" ? x : x.b ? el("b", { text: x.b }) : el("button", { type: "button", class: "mlink", text: x.m, title: "Xem phút " + x.m, onclick: () => selectMinute(x.m) }))));
  document.querySelectorAll("#qTabs button").forEach(b => b.setAttribute("aria-selected", String(b.dataset.mode === state.mode)));
  $("chartTools").hidden = state.mode !== "gia";
  document.querySelector(".sim").hidden = state.mode !== "chi-phi";
}
function setMode(mode) {
  if (!mode || mode === state.mode) return;
  state.mode = mode;
  if (state.s) { sizeChart(); chart.set(chartData()); renderInsight(); renderSim(state.minute); }
}
function sizeChart() {
  const base = state.mode === "cung-cau" ? (innerWidth <= 820 ? 560 : 600) : (innerWidth <= 820 ? 480 : 520);
  const extra = state.mode === "gia" ? (state.studies.has("rsi") ? 98 : 0) + (state.studies.has("macd") ? 98 : 0) : 0;
  $("chart").style.height = base + extra + "px";
}
function renderLegend() {
  const items = [["var(--up)", "Nến tăng"], ["var(--down)", "Nến giảm"], ["var(--ref)", "Đứng giá / đóng cửa phiên trước"], ["var(--c-vol-hot)", "Cột vượt trần (ghi số thật)"],
    ["var(--c-spread)", "Sổ lệnh: bộ thu của mình"], ["var(--c-bb)", "Sổ lệnh: dữ liệu bổ sung"], ["var(--cursor)", "Bộ thu mở, không bản tin"], ["var(--line-2)", "Bộ thu tắt", true], ["var(--down)", "Cảnh báo mức cao"], ["var(--ref)", "Cảnh báo mức vừa"]];
  $("chartLegend").replaceChildren(...items.map(([c, t, h]) => el("span", {}, el("i", { class: h ? "hatch" : "", style: "--c:" + c }), t)));
}
function selectMinute(m, push = true) {
  if (!m) return;
  state.minute = m; chart.select(m); $("minuteSelect").value = m;
  renderReadout(state.hover || m); renderSnapshot(m); renderStudies(m); renderSim(m);
  if (push) { state.follow = false; writeHash(); }
}
function step(delta) {
  const i = SoChart.INDEX[state.minute] ?? 0;
  selectMinute(SoChart.SLOTS[Math.max(0, Math.min(SoChart.SLOTS.length - 1, i + delta))]);
}
function renderReadout(m) {
  const s = state.s, bar = s.bars.find(b => b[0] === m), bk = s.book.find(r => r.m === m);
  const parts = [el("span", { class: "t", text: m })];
  if (bar) parts.push(el("span", {}, "O ", el("b", { text: num(bar[1]) })), el("span", {}, "H ", el("b", { text: num(bar[2]) })), el("span", {}, "L ", el("b", { text: num(bar[3]) })),
    el("span", {}, "C ", el("b", { class: tone(bar[4] - bar[1]), text: num(bar[4]) })), el("span", {}, "KL ", el("b", { text: num(bar[5]) })));
  else parts.push(el("span", { text: phaseOf(m) === "ato" || phaseOf(m) === "atc" ? "Không có nến từng phút trong " + (phaseOf(m) === "ato" ? "ATO" : "ATC") : "Không có nến" }));
  if (bk) parts.push(el("span", {}, "Spread ", el("b", { text: num(bk.spread, 1) + " bps" })), el("span", {}, "Mất cân bằng ", el("b", { class: tone(bk.imb), text: sgn(bk.imb * 100, 1) })));
  else parts.push(el("span", { text: "Không có sổ lệnh" }));
  $("readout").replaceChildren(...parts);
}
function renderStudies(m) {
  const box = $("studyValues"), st = state.studies, s = state.s;
  if (!st.size) { box.hidden = true; return; }
  const i = s.bars.findIndex(b => b[0] === m);
  const v = (k, need, d = 0) => i < 0 ? "—" : Number.isFinite(state.ind[k][i]) ? sgn(state.ind[k][i], d, "").replace(/^\+/, "") : `— (cần ${need} nến, mới có ${i + 1})`;
  const parts = [el("b", { text: i < 0 ? m + " · không có nến" : m })];
  if (st.has("sma")) parts.push(el("span", { text: "SMA20 " + v("sma", 20, 1) }));
  if (st.has("ema")) parts.push(el("span", { text: "EMA9 " + v("ema", 9, 1) }));
  if (st.has("bb")) parts.push(el("span", { text: "BB " + (i >= 19 ? [v("lower", 20, 1), v("sma", 20, 1), v("upper", 20, 1)].join(" / ") : v("sma", 20)) }));
  if (st.has("rsi")) parts.push(el("span", { text: "RSI14 " + v("rsi", 15, 1) }));
  if (st.has("macd")) parts.push(el("span", { text: "MACD " + v("macd", 26, 2) + " · tín hiệu " + v("signal", 34, 2) + " · hist " + v("hist", 34, 2) }));
  box.replaceChildren(...parts); box.hidden = false;
}
function renderSnapshot(m) {
  const s = state.s, bar = s.bars.find(b => b[0] === m), bk = s.book.find(r => r.m === m);
  const cov = s.coverage[SoChart.INDEX[m]];
  $("snapTitle").textContent = m; $("snapPhase").textContent = PHASE[phaseOf(m)];
  $("snapBar").className = "snap-bar" + (bar ? "" : " missing");
  $("snapBar").replaceChildren(...(bar ? [["Mở", bar[1]], ["Cao", bar[2]], ["Thấp", bar[3]], ["Đóng", bar[4]], ["KL", bar[5]]].map(([k, v]) => el("div", {}, k, el("b", { text: num(v) })))
    : [el("div", { text: phaseOf(m) === "ato" ? "Trong ATO chưa có nến từng phút. Nến 09:15 gồm khối lượng khớp mở cửa." : phaseOf(m) === "atc" ? "Trong ATC chưa có nến từng phút. Kết quả khớp đóng cửa nằm ở nến 14:45." : "Không có nến 1 phút ở phút này." })]));
  const book = $("snapBook"), met = $("snapMetrics"), read = $("snapRead"), src = $("snapSrc");
  if (!bk) {
    let title = "Không có ảnh sổ lệnh", why;
    if (!s.book.length) { title = "Ngày này không có sổ lệnh"; why = `Bộ thu realtime không chạy ngày ${dm(s.day)}. Phần giá và khối lượng vẫn đọc từ nến 1 phút.`; }
    else if (cov && cov[2] === "gap") why = "Bộ thu đã mở nhưng chưa ghi được bản tin hợp lệ trong phút này (đang xác thực, mất kết nối hoặc bản tin bị loại).";
    else if (s.firstFrame && m < s.firstFrame.slice(0, 5)) why = `Bộ thu bắt đầu ghi sổ lệnh lúc ${s.firstFrame}, sau phút này. Không thể thu bù sổ lệnh từ quá khứ.`;
    else if (m === "14:45") why = "Ảnh sổ lệnh ghi đến 14:44; phút 14:45 chỉ có nến khớp đóng cửa.";
    else why = "Bộ thu không chạy ở phút này.";
    book.replaceChildren(el("div", { class: "empty-state" }, el("h4", { text: title }), el("p", { text: why })));
    met.replaceChildren(); read.replaceChildren(); src.replaceChildren("Phút thiếu được để trống, không nội suy.");
    return;
  }
  const maxQ = Math.max(1, ...bk.b.map(x => x[1]), ...bk.a.map(x => x[1]));
  const rows = [0, 1, 2].map(i => {
    const b = bk.b[i], a = bk.a[i];
    return el("tr", {},
      el("td", { class: "q b", style: b ? `--w:${b[1] / maxQ * 100}%` : "", text: b ? num(b[1]) : "—" }), el("td", { class: "p b", text: b ? num(b[0]) : "—" }),
      el("td", { class: "lvl", text: i + 1 }),
      el("td", { class: "p a", text: a ? num(a[0]) : "—" }), el("td", { class: "q a", style: a ? `--w:${a[1] / maxQ * 100}%` : "", text: a ? num(a[1]) : "—" }));
  });
  const parts = [el("table", { class: "ladder", "aria-label": `Sổ lệnh ba mức lúc ${bk.t.slice(0, 8)}` },
    el("thead", {}, el("tr", {}, ["KL mua", "Giá mua", "", "Giá bán", "KL bán"].map(h => el("th", { text: h })))), el("tbody", {}, rows))];
  if (Number.isFinite(bk.imb)) {
    const share = (1 + bk.imb) / 2 * 100;
    parts.push(el("div", { class: "balance" },
      el("div", { class: "balance-legend" }, el("span", { class: "b", text: `MUA ${num(share, 1)}%` }), el("span", { class: "a", text: `BÁN ${num(100 - share, 1)}%` })),
      el("div", { class: "balance-bar", role: "img", "aria-label": `Chờ mua chiếm ${num(share, 1)} phần trăm khối lượng ba mức` }, el("i", { style: `width:${share}%` }))));
  }
  book.replaceChildren(...parts);
  const metric = (label, value, small, anchor) => el("div", { class: "metric" },
    el("span", {}, label, el("a", { href: "#/cach-doc", "aria-label": "Cách tính " + label, onclick: e => { e.preventDefault(); openGuide(anchor); } }, "?")),
    el("b", { text: value }), el("small", { text: small }));
  met.replaceChildren(
    metric("Spread", Number.isFinite(bk.spread) ? num(bk.spread, 1) + " bp" : "—", bk.spreadVnd != null ? `${num(bk.spreadVnd)} đ · ${num(bk.ticks, 2)} bước` : "thiếu giá hai phía", "g-spread"),
    metric("Độ sâu", bk.depth != null ? short(bk.depth) : "—", bk.bq != null ? `${short(bk.bq)} / ${short(bk.aq)}` : "thiếu 3 mức", "g-depth"),
    metric("Mất CB", Number.isFinite(bk.imb) ? sgn(bk.imb * 100, 1) : "—", Number.isFinite(bk.imb) ? (bk.imb > 0 ? "nghiêng mua" : bk.imb < 0 ? "nghiêng bán" : "cân bằng") : "", "g-depth"));
  const say = [], t = bk.t.slice(0, 8);
  if (bk.spreadVnd != null) say.push(`Lúc ${t}, giá bán thấp nhất ${num(bk.a[0][0])} đ cao hơn giá mua cao nhất ${num(bk.b[0][0])} đ là ${num(bk.spreadVnd)} đ` +
    (Math.abs(bk.ticks - 1) < 1e-9 ? ", đúng một bước giá, mức hẹp nhất có thể" : `, tức ${num(bk.ticks, 2)} bước giá`) + ` (${num(bk.spread, 1)} bps). Mua ngay ở giá bán tốt nhất rồi bán ngay ở giá mua tốt nhất sẽ mất khoảng ${num(bk.spread / 100, 2)}% do chênh giá, chưa tính phí.`);
  else say.push(`Lúc ${t}, sổ lệnh thiếu giá ở một phía hoặc giá chéo nhau${phaseOf(m) === "ato" || phaseOf(m) === "atc" ? " (thường gặp khi khớp lệnh định kỳ)" : ""}, nên không tính spread.`);
  if (bk.bq > 0 && bk.aq > 0) {
    const r = bk.bq / bk.aq;
    say.push(`Ba mức đầu có ${num(bk.bq)} cp chờ mua và ${num(bk.aq)} cp chờ bán: ` + (Math.abs(r - 1) < .05 ? "hai phía gần tương đương." : r > 1 ? `phía mua gấp ${num(r, 1)} lần phía bán.` : `phía bán gấp ${num(1 / r, 1)} lần phía mua.`) + " Đây là lệnh đang chờ tại thời điểm chụp, có thể bị hủy hoặc sửa ngay sau.");
  }
  if (phaseOf(m) === "ato" || phaseOf(m) === "atc") say.push("Đây là giai đoạn khớp lệnh định kỳ: lệnh chưa khớp liên tục, giá trên sổ chỉ là giá chờ.");
  if (bk.baseN >= 5 && Number.isFinite(bk.ticksP75)) say.push(`So với cùng phút ở ${bk.baseN} ngày trước: P75 spread ${num(bk.ticksP75, 1)} bước giá, P25 độ sâu ${short(bk.depthP25)} cp. ` + (bk.ticks > bk.ticksP75 && bk.depth < bk.depthP25 ? "Phút này spread rộng hơn và độ sâu mỏng hơn mức thường gặp." : bk.depth < bk.depthP25 ? "Độ sâu mỏng hơn mức thường gặp, nhưng spread không rộng hơn." : "Phút này không vượt đồng thời hai ngưỡng."));
  else say.push(`Chưa đủ 5 ngày sổ lệnh trước đó ở cùng phút để so mức thường gặp (hiện có ${bk.baseN}).`);
  if (bk.q) say.push("Ghi chú chất lượng của bộ thu: " + bk.q + ".");
  const fl = (s.flow || []).find(r => r[0] === m);
  if (fl) say.push(`Khớp trong phút (từng lần khớp): ${num(fl[1])} cp qua ${num(fl[5])} lệnh khớp; mua chủ động ${num(fl[2])}, bán chủ động ${num(fl[3])}` + (fl[4] ? `, không rõ bên ${num(fl[4])}` : "") + " cp.");
  read.replaceChildren(...say.map(x => el("p", { text: x })));
  src.replaceChildren(el("span", { class: "tag " + (bk.nguon === "ban" ? "src-ban" : "info"), text: bk.nguon === "ban" ? "Nguồn: dữ liệu bổ sung" : "Nguồn: bộ thu của mình" }), ` SSI ${bk.src || "—"} · nhận ${t}${bk.t.slice(8, 12)} · ${bk.used}/${bk.frames} bản tin hợp lệ trong phút · `,
    el("button", { type: "button", onclick: () => openRaw(bk.id), text: "bản tin gốc #" + bk.id }));
}


/* ---------------- MÔ PHỎNG KHỚP NGAY */
const PRESETS = [10000, 50000, 100000, 500000, 1000000];
function renderSim(m) {
  const s = state.s; if (!s || !$("simResult")) return;
  const { side, qty } = state.sim, bk = s.book.find(r => r.m === m);
  $("simSide").querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.side === side)));
  if (document.activeElement !== $("simQty")) $("simQty").value = qty;
  const box = $("simResult");
  if (!bk) {
    box.replaceChildren(el("div", { class: "empty-state" }, el("h4", { text: `Không có ảnh sổ lệnh lúc ${m}` }), el("p", { text: "Chọn một phút có sổ lệnh trên biểu đồ để mô phỏng." })));
  } else {
    const r = moPhong(bk.b, bk.a, side, qty);
    const pct = r.filled / qty * 100;
    const kids = [el("p", { class: "fine", text: `Ảnh sổ lệnh ${bk.t.slice(0, 8)} · ${side === "mua" ? "mua ăn phía bán" : "bán ăn phía mua"}` }),
      el("div", { class: "sim-kpis" },
        kv("Khớp trong 3 mức", num(pct, 1) + "%", `${num(r.filled)} / ${num(qty)} cp`),
        kv("Giá khớp TB (VWAP)", num(r.vwap, 1), r.mid ? `giá giữa ${num(r.mid, 1)}` : ""),
        kv("Trượt giá vs giữa", r.slipMid != null ? num(r.slipMid, 1) + " bp" : "—", r.slipMid != null ? `≈ ${num(Math.abs(r.vwap - r.mid) * r.filled)} đ` : ""))];
    if (r.levels.length) kids.push(el("table", { class: "sim-fills" }, el("tbody", {}, r.levels.map(([p, q], i) => el("tr", {}, el("td", { text: `Mức ${i + 1}` }), el("td", { text: num(p) + " đ" }), el("td", { text: "× " + num(q) + " cp" }))))));
    const notes = [];
    notes.push(`Giá trị khớp ${num(r.value)} đ; phải trả thêm ${num(r.slipBest, 1)} bps so với giá ${side === "mua" ? "bán" : "mua"} tốt nhất do đi sâu vào sổ.`);
    if (r.unfilled > 0) notes.push(`Còn ${num(r.unfilled)} cp vượt tổng 3 mức giá: không đủ dữ liệu để biết giá khớp phần này, web không ngoại suy.`);
    if (!r.lotOk) notes.push("Khối lượng không phải bội số 100 (lô chẵn HOSE).");
    notes.push("Chưa gồm phí, thuế; giả định sổ lệnh đứng yên trong lúc khớp.");
    kids.push(el("p", { class: "sim-note", text: notes.join(" ") }));
    box.replaceChildren(...kids);
  }
  drawSimDay(m);
}
function drawSimDay(m) {
  const s = state.s, { side, qty } = state.sim, cv = $("simChart");
  const pts = s.book.filter(r => (r.m >= "09:15" && r.m < "11:30") || (r.m >= "13:00" && r.m < "14:30")).map(r => ({ m: r.m, r: moPhong(r.b, r.a, side, qty) })).filter(x => x.r.slipMid != null);
  $("simDaySub").textContent = pts.length ? `${num(qty)} cp · ${side === "mua" ? "mua" : "bán"} · ${pts.length} phút khớp liên tục có sổ` : "Ngày này không có sổ lệnh";
  const W = cv.clientWidth, H = cv.clientHeight; if (!W) return;
  const dpr = devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  SoChart.palette(); const C = SoChart.COLORS;
  const L = 44, R = W - 8, T = 10, B = H - 22, N = SoChart.SLOTS.length + 7, PM = SoChart.INDEX["13:00"];
  const x = mm => { const i = SoChart.INDEX[mm]; return L + (i + (i >= PM ? 7 : 0) + .5) / N * (R - L); };
  g.font = '11px "SP Mono",monospace'; g.fillStyle = C.ink3; g.textAlign = "center";
  for (const t of ["09:15", "10:00", "11:00", "13:00", "14:00", "14:29"]) g.fillText(t === "14:29" ? "14:30" : t, x(t), H - 6);
  if (!pts.length) { g.fillText("Không có sổ lệnh", (L + R) / 2, H / 2); $("simStats").replaceChildren(); return; }
  const vals = pts.map(p => p.r.slipMid).sort((a, b) => a - b);
  const hi = Math.max(vals[Math.floor(vals.length * .98)] * 1.15, 1);
  const y = v => B - Math.min(v, hi) / hi * (B - T);
  g.textAlign = "right";
  for (const f of [0, .5, 1]) { g.strokeStyle = C.rule2; g.beginPath(); g.moveTo(L, y(hi * f)); g.lineTo(R, y(hi * f)); g.stroke(); g.fillText(num(hi * f, hi < 20 ? 1 : 0), L - 6, y(hi * f) + 4); }
  for (const p of pts) if (p.r.unfilled > 0) { g.fillStyle = SoChart.alpha(C.down, .22); g.fillRect(x(p.m) - 1.5, T, 3, B - T); }
  g.strokeStyle = C.spread; g.lineWidth = 1.6; g.beginPath(); let prev = null;
  for (const p of pts) { const i = SoChart.INDEX[p.m]; if (prev === null || i !== prev + 1) g.moveTo(x(p.m), y(p.r.slipMid)); else g.lineTo(x(p.m), y(p.r.slipMid)); prev = i; }
  g.stroke();
  if (m in SoChart.INDEX) { g.strokeStyle = C.cursor; g.lineWidth = 1.4; g.beginPath(); g.moveTo(x(m), T); g.lineTo(x(m), B); g.stroke(); }
  const full = pts.filter(p => p.r.unfilled === 0).length;
  const med = vals[Math.floor((vals.length - 1) / 2)], p90 = vals[Math.floor((vals.length - 1) * .9)];
  const byM = Object.fromEntries(s.book.map(r => [r.m, r]));
  const cap = pts.map(p => side === "mua" ? byM[p.m].aq : byM[p.m].bq).filter(Number.isFinite).sort((a, b) => a - b);
  $("simStats").replaceChildren(
    kv("Trượt giá trung vị", num(med, 1) + " bp", "so với giá giữa"),
    kv("Trượt giá P90", num(p90, 1) + " bp", "10% phút tệ nhất"),
    kv("Khớp đủ trong 3 mức", num(full / pts.length * 100, 0) + "%", `${full}/${pts.length} phút`),
    kv(`Sức chứa 3 mức ${side === "mua" ? "bán" : "mua"}`, short(cap[Math.floor((cap.length - 1) / 2)]), "trung vị (cp)"));
}

/* ---------------- CẢNH BÁO */
const ALERT_MODE = { spread: "chi-phi", depth: "cung-cau", imbalance: "cung-cau", volume: "gia", jump: "gia" };
const SEVTXT = { cao: "Cao", "vừa": "Vừa" };
function renderAlerts() {
  const s = state.s; if (!s) return;
  const al = s.alerts || [], f = state.cbFilter;
  $("navAlerts").textContent = al.filter(a => a.severity === "cao").length || "";
  $("cbTitle").textContent = `Cảnh báo · ${s.symbol} · ${dmy(s.day)}`;
  const types = Object.keys(s.rules);
  $("cbMeter").replaceChildren(meter("Tổng cảnh báo", String(al.length), "sự kiện"), meter("Mức cao", String(al.filter(a => a.severity === "cao").length), ""),
    meter("Phút bị ảnh hưởng", String(al.reduce((n, a) => n + a.minutes, 0)), s.book.length ? "" : "chỉ quy tắc dựa trên nến"));
  $("cbFilter").replaceChildren(...[["all", "Tất cả"], ...types.map(t => [t, s.rules[t].name])].map(([k, t]) => el("button", { type: "button", "aria-pressed": String(f === k), text: t + (k === "all" ? ` ${al.length}` : ` ${al.filter(a => a.type === k).length}`), onclick: () => { state.cbFilter = k; renderAlerts(); } })));
  const rows = al.filter(a => f === "all" || a.type === f);
  $("cbListTitle").textContent = `Danh sách (${rows.length})`;
  $("cbTable").replaceChildren(el("thead", {}, el("tr", {}, ["Thời gian", "Loại", "Mức", "Chi tiết (tại đỉnh)", "Phút"].map((h, i) => el("th", { class: i === 4 ? "n" : "", text: h })))),
    el("tbody", {}, rows.length ? rows.map(a => el("tr", { tabindex: "0", title: "Mở phút " + a.peakAt + " trên biểu đồ", onclick: () => go({ view: "phan-tich", minute: a.peakAt, mode: ALERT_MODE[a.type] }), onkeydown: e => { if (e.key === "Enter") go({ view: "phan-tich", minute: a.peakAt, mode: ALERT_MODE[a.type] }); } },
      el("td", { class: "t", text: a.start === a.end ? a.start : `${a.start}–${a.end}` }), el("td", { text: a.name }),
      el("td", {}, el("span", { class: "sev " + (a.severity === "cao" ? "cao" : "vua"), text: SEVTXT[a.severity] })),
      el("td", { text: `${a.peakAt}: ${a.detail}` }), el("td", { class: "n", text: a.minutes })))
      : [el("tr", {}, el("td", { colspan: "5", class: "muted", text: "Không có cảnh báo nào theo bộ lọc này." }))]));
  $("cbRules").replaceChildren(...types.map(t => el("div", { class: "rule" }, el("b", {}, s.rules[t].name, " ", el("span", { class: "cnt", text: "· " + al.filter(a => a.type === t).length })), el("p", { text: s.rules[t].basis }))),
    el("p", { class: "fine", text: s.book.length ? "Spread, độ sâu và mất cân bằng dùng ảnh sổ lệnh cuối phút; khối lượng và giá dùng nến 1 phút." : "Ngày này không có sổ lệnh: chỉ chạy được hai quy tắc dựa trên nến (khối lượng, giá)." }));
}
function renderGuideRules() {
  const s = state.s; if (!s || !$("guideRules")) return;
  $("guideRules").replaceChildren(...Object.values(s.rules).map(r => el("p", {}, el("b", { text: r.name + ": " }), r.basis)),
    el("p", { text: "Mức cao/vừa giúp ưu tiên xem; không phải xác suất hay tín hiệu giao dịch. Trang Xu hướng có phần đánh giá các quy tắc trên toàn bộ phiên đã lưu." }));
}

/* ---------------- XU HƯỚNG */
const METRICS = {
  spread: ["Spread trung vị", "bps", r => r.spreadMedian, 1], depth: ["Độ sâu 3 mức trung vị", "cp", r => r.depthMedian, 0],
  imb: ["Mất cân bằng trung vị", "%", r => r.imbMedian == null ? null : r.imbMedian * 100, 1], vol: ["Khối lượng", "cp", r => r.volume, 0],
  chg: ["± so với tham chiếu", "%", r => Number.isFinite(r.chgRef) ? r.chgRef : r.chgPrev, 2], alerts: ["Số cảnh báo", "sự kiện", r => r.alertTotal, 0] };
async function loadTrends() {
  try {
    if (!state.tr) { $("xhSub").textContent = "Đang tính xu hướng cho tất cả phiên đã lưu…"; state.tr = await api("/api/xu-huong"); }
    if (state.view === "xu-huong") renderTrends();
  } catch (e) { showError(e); }
}
function svgFrame(svg) { svg.replaceChildren(); const W = svg.clientWidth || 600, H = svg.clientHeight || 240; svg.setAttribute("viewBox", `0 0 ${W} ${H}`); return [W, H]; }
function renderTrends() {
  const tr = state.tr, mk = state.xhMetric, [label, unit, get, dg] = METRICS[mk];
  $("xhSub").textContent = `${tr.days.length} phiên có nến (${dm(tr.days[0])}–${dm(tr.days.at(-1))}), trong đó ${tr.bookDays.length} phiên có sổ lệnh (${tr.bookDays.map(dm).join(", ")}). Ngày nghỉ: ${tr.holidays.map(dm).join(", ") || "—"}.`;
  $("xhMetric").replaceChildren(...Object.entries(METRICS).map(([k, v]) => el("button", { type: "button", "aria-pressed": String(k === mk), text: v[0].replace(" trung vị", " TV"), onclick: () => { state.xhMetric = k; renderTrends(); } })));
  $("xhChartTitle").textContent = `${label} theo phiên`;
  $("xhChartNote").textContent = ["spread", "depth", "imb"].includes(mk) ? "Trung vị các phút khớp liên tục có sổ lệnh; phiên không có sổ để trống" : mk === "alerts" ? "Ngày không có sổ chỉ chạy được quy tắc dựa trên nến" : "Từ nến 1 phút đã khử trùng";
  // biểu đồ cột nhóm
  const svg = $("xhChart"), [W, H] = svgFrame(svg), L = 64, R = W - 8, T = 12, B = H - 26;
  const days = tr.days, vals = SYMBOLS.flatMap(sy => tr.daily[sy].map(get)).filter(Number.isFinite);
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals) || 1, span = hi - lo || 1;
  const y = v => T + (hi - v) / span * (B - T), gw = (R - L) / days.length, bw = Math.min(16, gw / 4);
  for (const f of [0, .25, .5, .75, 1]) { const v = lo + span * f; svg.append(svgEl("line", { x1: L, x2: R, y1: y(v), y2: y(v), class: "grid" })); const t = svgEl("text", { x: L - 6, y: y(v) + 4, "text-anchor": "end" }); t.textContent = Math.abs(v) >= 1e6 ? num(v / 1e6, 1) + " tr" : num(v, Math.abs(span) < 10 ? 1 : 0); svg.append(t); }
  days.forEach((d, i) => {
    const every = gw < 30 ? 3 : gw < 44 ? 2 : 1;
    if ((days.length - 1 - i) % every === 0) { const t = svgEl("text", { x: L + gw * (i + .5), y: H - 8, "text-anchor": "middle" }); t.textContent = dm(d); svg.append(t); }
    SYMBOLS.forEach((sy, j) => {
      const r = tr.daily[sy][i], v = get(r), x0 = L + gw * (i + .5) + (j - 1) * (bw + 2) - bw / 2;
      if (!Number.isFinite(v)) { svg.append(svgEl("rect", { x: x0, y: y(0) - 2, width: bw, height: 2, style: "fill:var(--line-2)" })); return; }
      const rect = svgEl("rect", { x: x0, y: Math.min(y(v), y(0)), width: bw, height: Math.max(1, Math.abs(y(v) - y(0))), rx: 2, style: `fill:${SYMCOL[sy]};opacity:${d === state.day ? 1 : .7}` });
      const tt = svgEl("title"); tt.textContent = `${sy} ${dm(d)}: ${num(v, dg)} ${unit}`; rect.append(tt); svg.append(rect);
    });
  });
  svg.setAttribute("aria-label", `${label} theo phiên của SSI, HPG, FPT`);
  $("xhLegend").replaceChildren(...SYMBOLS.map(sy => el("span", {}, el("i", { style: "--c:" + SYMCOL[sy] }), sy)), el("span", { class: "muted", text: "· phiên đang chọn tô đậm" }));
  // hồ sơ trong ngày
  const pf = $("pfChart"), [W2, H2] = svgFrame(pf), L2 = 44, R2 = W2 - 8, T2 = 10, B2 = H2 - 24, N = SoChart.SLOTS.length + 7, PM = SoChart.INDEX["13:00"];
  const px = m => { const i = SoChart.INDEX[m]; return L2 + (i + (i >= PM ? 7 : 0) + .5) / N * (R2 - L2); };
  const all = SYMBOLS.flatMap(sy => tr.profile[sy].map(p => p.spread)); const hi2 = Math.max(...all, 1) * 1.08;
  const py = v => B2 - v / hi2 * (B2 - T2);
  for (const f of [0, .5, 1]) { pf.append(svgEl("line", { x1: L2, x2: R2, y1: py(hi2 * f), y2: py(hi2 * f), class: "grid" })); const t = svgEl("text", { x: L2 - 6, y: py(hi2 * f) + 4, "text-anchor": "end" }); t.textContent = num(hi2 * f, 0); pf.append(t); }
  for (const tk of ["09:15", "10:00", "11:00", "13:00", "14:00"]) { const t = svgEl("text", { x: px(tk), y: H2 - 6, "text-anchor": "middle" }); t.textContent = tk; pf.append(t); }
  for (const sy of SYMBOLS) {
    let d = "", prev = null;
    for (const p of tr.profile[sy]) { const i = SoChart.INDEX[p.m]; d += (prev !== null && i === prev + 1 ? "L" : "M") + px(p.m).toFixed(1) + " " + py(p.spread).toFixed(1); prev = i; }
    pf.append(svgEl("path", { d, fill: "none", style: `stroke:${SYMCOL[sy]}`, "stroke-width": 1.5 }));
  }
  pf.setAttribute("aria-label", "Spread trung bình theo từng phút, cộng dồn các phiên có sổ lệnh");
  $("pfNote").textContent = `bps · TB qua ${tr.bookDays.length} phiên có sổ`;
  // bản đồ nhiệt độ phủ
  drawHeat();
  // đánh giá
  const ev = tr.evaluation, f2 = x => x == null ? "—" : "×" + num(x, 2);
  $("evTable").replaceChildren(el("thead", {}, el("tr", {}, ["Quy tắc", "Số cảnh báo", "Biến động giá 5' sau: TB", "trung vị", "% cao hơn nền", "Spread 5' sau: TB", "trung vị", "% cao hơn nền"].map((h, i) => el("th", { class: i ? "n" : "", text: h })))),
    el("tbody", {}, ev.rows.map(r => el("tr", {}, el("td", { text: r.name }), el("td", { class: "n", text: r.n }),
      el("td", { class: "n", text: f2(r.move.mean) }), el("td", { class: "n", text: f2(r.move.median) }), el("td", { class: "n", text: r.move.above == null ? "—" : num(r.move.above * 100, 0) + "% (n=" + r.move.n + ")" }),
      el("td", { class: "n", text: f2(r.spread.mean) }), el("td", { class: "n", text: f2(r.spread.median) }), el("td", { class: "n", text: r.spread.above == null ? "—" : num(r.spread.above * 100, 0) + "% (n=" + r.spread.n + ")" })))));
  $("evNote").textContent = "Cách đọc: ×1,00 = bằng mức nền của chính mã-ngày đó (trung bình |Δ giá| mọi cửa sổ 5 phút; spread trung vị). Thống kê mô tả trên mẫu nhỏ, chưa kiểm định, không phải xác suất sinh lời hay tín hiệu giao dịch; sẽ thay đổi khi có thêm phiên.";
  // bảng theo phiên
  $("dyTitle").textContent = `Bảng theo phiên · ${state.symbol}`;
  const H3 = ["Phiên", "Đóng cửa", "± tham chiếu*", "Biên độ", "Khối lượng", "Spread TV", "% 1 bước", "Độ sâu TV", "Mất CB TV", "Sổ lệnh", "Cảnh báo"];
  $("dyTable").replaceChildren(el("thead", {}, el("tr", {}, H3.map((h, i) => el("th", { class: i ? "n" : "", text: h })))),
    el("tbody", {}, [...tr.daily[state.symbol]].reverse().map(r => el("tr", { tabindex: "0", style: "cursor:pointer", onclick: () => go({ day: r.day, view: "phan-tich" }) },
      el("td", { class: "t", text: dmy(r.day) }), el("td", { class: "n", text: num(r.close) }), el("td", { class: "n " + tone(Number.isFinite(r.chgRef) ? r.chgRef : r.chgPrev), text: sgn(Number.isFinite(r.chgRef) ? r.chgRef : r.chgPrev) }),
      el("td", { class: "n", text: r.rangePct == null ? "—" : num(r.rangePct, 2) + "%" }), el("td", { class: "n", text: num(r.volume) }),
      el("td", { class: "n", text: num(r.spreadMedian, 1) }), el("td", { class: "n", text: r.oneTickShare == null ? "—" : num(r.oneTickShare * 100, 0) + "%" }),
      el("td", { class: "n", text: num(r.depthMedian) }), el("td", { class: "n " + tone(r.imbMedian), text: r.imbMedian == null ? "—" : sgn(r.imbMedian * 100, 1) }),
      el("td", { class: "n", text: r.book ? `${r.bookCont}/225 · ${r.sources.map(x => x === "minh" ? "mình" : "bổ sung").join("+")}` : "—" }), el("td", { class: "n", text: r.alertTotal })))));
  $("dyTitle").textContent = `Bảng theo phiên · ${state.symbol} · *ngày không có giá tham chiếu dùng giá đóng cửa phiên trước`;
}
function drawHeat() {
  const tr = state.tr, cv = $("hmChart"), rows = [...tr.heat[state.symbol]].reverse();
  const W = cv.clientWidth, H = cv.clientHeight; if (!W) return;
  const dpr = devicePixelRatio || 1; cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  SoChart.palette(); const C = SoChart.COLORS;
  const L = 50, R = W - 6, T = 4, B = H - 20, N = SoChart.SLOTS.length + 7, PM = SoChart.INDEX["13:00"];
  const rh = (B - T) / rows.length, cw = (R - L) / N;
  const col = { o: C.spread, f: C.bb, g: C.cursor, b: SoChart.alpha(C.ink3, .35), ".": C.rule2 };
  g.font = '11px "SP Mono",monospace'; g.textAlign = "right"; g.fillStyle = C.ink3;
  rows.forEach((r, i) => {
    g.fillStyle = C.ink3; g.fillText(dm(r.day), L - 6, T + rh * (i + .5) + 4);
    [...r.cells].forEach((c, j) => { g.fillStyle = col[c]; g.fillRect(L + (j + (j >= PM ? 7 : 0)) * cw, T + rh * i + 1, cw + .4, rh - 2); });
  });
  g.textAlign = "center"; g.fillStyle = C.ink3;
  for (const tk of ["09:00", "10:00", "11:00", "13:00", "14:00"]) { const j = SoChart.INDEX[tk]; g.fillText(tk, L + (j + (j >= PM ? 7 : 0)) * cw, H - 5); }
  $("hmNote").textContent = state.symbol;
  $("hmLegend").replaceChildren(...[["var(--c-spread)", "Sổ lệnh của mình"], ["var(--c-bb)", "Sổ lệnh bổ sung"], ["var(--cursor)", "Bộ thu mở, không bản tin"], ["var(--text-3)", "Chỉ có nến"], ["var(--line)", "Không có dữ liệu"]].map(([c, t]) => el("span", {}, el("i", { style: "--c:" + c }), t)));
}

/* ---------------- KẾT LUẬN */
function renderConclusion() {
  const s = state.s, q = s.quote;
  $("clTitle").textContent = `Kết luận phiên ${s.symbol} · ${dmy(s.day)}`;
  const main = mainChg(q).v;
  $("clMeter").replaceChildren(
    meter("Đóng cửa", num(q.close), Number.isFinite(main) ? sgn(main) : ""),
    meter("Khối lượng", short(q.volume), q.volRatio ? "×" + num(q.volRatio, 2) + " TB" + q.volAvgDays : ""),
    meter("Sổ lệnh", s.book.length ? s.book.length + " phút" : "Không có", s.firstFrame ? "từ " + s.firstFrame : ""));
  const icon = { price: "₫", range: "↕", volume: "KL", spread: "bp", imbalance: "±", coverage: "%", none: "—" };
  $("conclusion").replaceChildren(...s.summary.map(f => el("article", { class: "panel fact" },
    el("div", { class: "fact-hd" }, el("span", { class: "ic", text: icon[f.key] || "•" }), el("h2", { class: "h2", text: f.title })),
    el("p", { text: f.text }),
    f.basis ? el("details", {}, el("summary", { text: "Cơ sở tính" }), el("p", { text: f.basis })) : null)));
}

/* ---------------- DỮ LIỆU */
async function renderData() {
  const body = $("logBody"), s = state.s;
  if (!s) return;
  try {
    state.dx = state.dx || await api("/api/chan-doan");
    const dx = state.dx;
    const tbl = (head, rows, numCols = []) => el("div", { class: "tbl-wrap" }, el("table", { class: "tbl" }, el("thead", {}, el("tr", {}, head.map((h, i) => el("th", { class: numCols.includes(i) ? "n" : "", text: h })))),
      el("tbody", {}, rows.map(r => el("tr", {}, r.map((c, i) => el("td", { class: numCols.includes(i) ? "n" : "", text: typeof c === "number" ? num(c) : c ?? "—" })))))));
    const panel = (title, cls, ...kids) => el("section", { class: "panel " + (cls || "") }, el("div", { class: "panel-hd" }, el("h2", { class: "h2", text: title })), el("div", { class: "panel-bd" }, ...kids));
    body.replaceChildren(
      panel(`Phiên đang xem · ${s.symbol} · ${dmy(s.day)}`, "",
        el("p", { class: "fine", text: `${s.provenance.bars} nến từ ${s.provenance.files.join(", ") || "—"}. ${s.provenance.conflicts.length} phút có hai lần tải khác giá trị (giữ bản tải sau). ${s.provenance.bookMinutes} phút có ảnh sổ lệnh.` }),
        s.provenance.conflicts.length ? tbl(["Phút", "Giữ O/H/L/C/V", "Bỏ O/H/L/C/V"], s.provenance.conflicts.map(c => [c.minute, c.kept.map(x => num(x)).join(" / "), c.dropped.map(x => num(x)).join(" / ")])) : null),
      panel("Các lần chạy bộ thu", "",
        s.runs.length ? tbl(["Buổi", "Mở", "Chốt", "Lý do", "Bản tin"], s.runs.map(r => [r.part, r.opened?.slice(11, 19), r.closed?.slice(11, 19), r.reason, r.frames]), [4]) : el("p", { class: "fine", text: "Không có lần chạy nào: ngày này bộ thu realtime không bật." }),
        s.drops.length ? el("p", { class: "fine", style: "margin-top:10px", text: `${s.drops.length} lần mất kết nối, nối lại sau ${num(Math.min(...s.drops.map(d => d.seconds)), 1)}–${num(Math.max(...s.drops.map(d => d.seconds)), 1)} giây.` }) : null),
      panel("CSV nến 1 phút · khử trùng theo (mã, phút)", "",
        tbl(["Mã", "File", "Dòng đọc", "Trùng y hệt", "Trùng khác GT", "Phút duy nhất"], SYMBOLS.map(k => { const c = dx.csv[k]; return [k, c.files.length, c.raw, c.exact, c.conflicts, c.unique]; }), [1, 2, 3, 4, 5]),
        el("details", { style: "margin-top:10px" }, el("summary", { class: "fine", text: "Danh sách file" }), tbl(["File", "Dòng", "Bỏ qua", "Từ", "Đến"], SYMBOLS.flatMap(k => dx.csv[k].files.map(f => [f.file, f.rows, f.skipped, f.first, f.last])), [1, 2]))),
      dx.db ? panel("SQLite sổ lệnh", "",
        el("p", { class: "fine", text: `${dx.db.file} · ${num(dx.db.size / 1048576, 1)} MB · ${num(dx.db.frames)} bản tin, ${num(dx.db.usable)} hợp lệ · ${num(dx.db.minutes)} ảnh cuối phút.` }),
        tbl(["Cờ chất lượng", "Dùng", "Số bản tin"], dx.db.quality.map(q => [q.q, q.usable ? "có" : "không", q.n]), [2])) : panel("SQLite sổ lệnh", "", el("p", { class: "fine", text: "Chưa có tệp SQLite." })),
      dx.sources && dx.sources.ban ? panel("Hai nguồn sổ lệnh", "",
        tbl(["Nguồn", "Tệp", "Bản tin", "Hợp lệ", "Ảnh cuối phút", "Đang dùng"], [["Bộ thu của mình", dx.sources.minh], ["Dữ liệu bổ sung", dx.sources.ban]].filter(x => x[1]).map(([n, x], i) =>
          [n, x.file, x.frames, x.usable, x.minutes, (dx.sources.used || {})[i ? "ban" : "minh"] || 0]), [2, 3, 4, 5]),
        el("p", { class: "fine", style: "margin-top:10px", text: `Quy tắc gộp: phút nào bộ thu của mình có ảnh sổ lệnh thì giữ; chỉ phút thiếu mới dùng dữ liệu bổ sung. Dữ liệu bổ sung: ${dx.sources.banMeta?.tep || ""}, nhập lúc ${(dx.sources.banMeta?.nhap_luc || "").slice(0, 16).replace("T", " ")}, xử lý bằng cùng hàm kiểm tra của bộ thu.` })) : null,
      dx.crossCheck ? panel("Đối chiếu chéo hai nguồn", "",
        el("p", { class: "fine", text: `${num(dx.crossCheck.n)} phút khớp liên tục cả hai nguồn cùng có ảnh sổ lệnh:` }),
        tbl(["Tiêu chí", "Trùng khớp"], [["Giá mua & bán tốt nhất", num(dx.crossCheck.bestPct, 1) + "%"], ["Giá cả 3 mức hai phía", num(dx.crossCheck.top3PricePct, 1) + "%"], ["Giá & khối lượng cả 3 mức", num(dx.crossCheck.top3AllPct, 1) + "%"], ["Cùng giờ SSI của bản tin", num(dx.crossCheck.sameTimePct, 1) + "%"]], [1]),
        el("p", { class: "fine", style: "margin-top:10px", text: "Lệch chủ yếu do hai máy chụp bản tin cuối phút ở thời điểm khác nhau một chút (khối lượng chờ đổi liên tục trong giây cuối). Theo ngày (giá tốt nhất): " + Object.entries(dx.crossCheck.byDay).map(([d, v]) => `${dm(d)} ${num(v.bestPct, 1)}% (n=${v.n})`).join(" · ") })) : null,
      panel(`Nhật ký sự kiện · ${dmy(s.day)}`, "wide", s.events.length ? el("ul", { class: "events" }, s.events.map(e => el("li", {}, el("time", { text: e.at }), e.note + (e.nguon === "ban" ? " [bổ sung]" : "")))) : el("p", { class: "fine", text: "Không có sự kiện." })),
      ...(state.ov.warnings.length ? [el("p", { class: "alert wide", text: state.ov.warnings.join(" · ") })] : []));
  } catch (e) { body.replaceChildren(el("p", { class: "alert", text: "Không đọc được nhật ký: " + e.message })); }
}

/* ---------------- tiện ích */
function openGuide(anchor) {
  showView("cach-doc");
  const sec = anchor && document.getElementById(anchor);
  if (sec) { sec.scrollIntoView({ block: "start" }); sec.classList.remove("flash"); void sec.offsetWidth; sec.classList.add("flash"); }
}
async function openRaw(id) {
  const dlg = $("raw"), body = $("rawBody");
  body.replaceChildren(el("p", { text: "Đang tải…" })); dlg.showModal();
  try {
    const f = STATIC ? (await fetch(`./data/khung/${state.s.day}_${state.s.symbol}.json`).then(r => r.json()))[id] : await api("/api/khung?id=" + id);
    if (!f) throw new Error("không có trong bản xuất");
    const raw = JSON.parse(f.raw), [bp, bv, ap, av] = raw;
    const b = +bp[0], a = +ap[0];
    const top3 = arr => arr.slice(0, 3).map(x => +x || 0);
    bv.splice(0, bv.length, ...top3(bv)); av.splice(0, av.length, ...top3(av));
    const re = b > 0 && a >= b ? (a - b) / ((a + b) / 2) * 1e4 : null;
    const bq = bv.slice(0, 3).reduce((x, y) => x + +y, 0), aq = av.slice(0, 3).reduce((x, y) => x + +y, 0);
    body.replaceChildren(
      el("p", { class: "fine", text: `frames #${f.id} · ${f.nguon === "ban" ? "dữ liệu bổ sung (bộ ghi HOSE của bạn, 10 mức; chỉ số tính trên 3 mức đầu)" : "bộ thu của mình"} · ${f.symbol} · phiên ${f.part.toLowerCase()} · giờ SSI ${f.source_time} · máy nhận ${f.received_at}` }),
      el("h3", { text: "Bốn mảng gốc: giá mua · KL mua · giá bán · KL bán" }),
      el("pre", { class: "raw", text: JSON.stringify(raw).replace(/\],\[/g, "],\n[") }),
      el("h3", { text: "Tính lại từ bản tin gốc" }),
      el("pre", { class: "raw", text:
        `spread  = (${num(a)} − ${num(b)}) ÷ ((${num(a)} + ${num(b)}) ÷ 2) × 10.000 = ${num(re, 4)} bps   [SQLite ${num(f.spread, 4)}]\n` +
        `độ sâu  = ${num(bq)} + ${num(aq)} = ${num(bq + aq)}   [SQLite ${num(f.depth)}]\n` +
        `mất CB  = (${num(bq)} − ${num(aq)}) ÷ ${num(bq + aq)} = ${num((bq - aq) / (bq + aq), 4)}   [SQLite ${num(f.imbalance, 4)}]` }),
      el("p", { class: "fine", text: f.quality ? "Cờ chất lượng: " + f.quality : "Bản tin hợp lệ, không có cờ chất lượng." }));
  } catch (e) { body.replaceChildren(el("p", { text: "Không đọc được bản tin: " + e.message })); }
}
const BGS = [["tron", "Trơn", "Mặc định, dịu mắt nhất"], ["luoi", "Lưới kỹ thuật", "Lưới mờ kiểu bản vẽ"], ["cuc-quang", "Cực quang", "Dải màu mờ chuyển động chậm"],
  ["dong-chay", "Dòng chảy", "Đường sóng dữ liệu"], ["do-sau", "Độ sâu sổ lệnh", "Các lớp đường độ sâu"],
  ["nen-nen", "Dải nến", "Nến và khối lượng mờ ở đáy"], ["sai-gon", "Sài Gòn về đêm", "Ảnh saigon.webp của dự án"]];
function setTheme(t) {
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("sp-theme", t); } catch {}
  document.querySelector('meta[name="theme-color"]').content = t === "dark" ? "#131519" : "#f3f6fa";
  document.querySelectorAll("[data-theme-opt]").forEach(b => b.setAttribute("aria-checked", String(b.dataset.themeOpt === t)));
  document.querySelectorAll("[data-theme-opt]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.themeOpt === t)));
  chart?.draw();
}
function setBg(v) {
  document.documentElement.dataset.bg = v;
  try { localStorage.setItem("sp-bg2", v); } catch {}
  document.querySelectorAll(".bg-opt").forEach(b => b.setAttribute("aria-checked", String(b.dataset.bg === v)));
}
function buildLook() {
  $("bgGrid").replaceChildren(...BGS.map(([k, name, sub]) => el("button", { class: "bg-opt", type: "button", role: "radio", "data-bg": k, onclick: () => setBg(k) },
    el("span", { class: "pv pv-" + k }, el("i")), el("b", { text: name }), el("small", { text: sub }))));
  document.querySelectorAll("[data-theme-opt]").forEach(b => b.onclick = () => setTheme(b.dataset.themeOpt));
  setBg(document.documentElement.dataset.bg || "tron");
}
const svgUse = id => { const s = svgEl("svg"); s.append(svgEl("use", { href: "#" + id })); return s; };
function tickClock() {
  $("clock").textContent = new Intl.DateTimeFormat("vi-VN", { timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(new Date()) + " ICT";
}
async function poll() {
  if (document.hidden || STATIC) return;
  try {
    const ov = await api("/api/tong-quan?" + new URLSearchParams({ day: state.day }));
    const sig = JSON.stringify(ov.days.map(d => [d.day, Object.values(d.symbols).map(x => [x.bars, x.book])])) + ov.status.live;
    if (sig !== state.sig) {
      const first = !state.sig; state.sig = sig;
      if (!first) { state.ov = ov; state.dx = null; state.tr = null; renderTop(); renderOverview(); await loadSession(true); }
    } else { state.ov.status = ov.status; state.ov.generatedAt = ov.generatedAt; renderTop(); }
  } catch { /* giữ màn hình hiện tại */ }
}

/* ---------------- khởi động */
function init() {
  chart = new SoChart.Chart($("chart"), {
    onSelect: m => selectMinute(m),
    onHover: m => { state.hover = m; if (state.s) renderReadout(m || state.minute); },
  });
  $("chart").addEventListener("keydown", e => {
    const n = e.shiftKey ? 10 : 1;
    if (e.key === "ArrowLeft") step(-n); else if (e.key === "ArrowRight") step(n);
    else if (e.key === "Home") selectMinute(SoChart.SLOTS[0]); else if (e.key === "End") selectMinute(SoChart.SLOTS.at(-1));
    else return;
    e.preventDefault();
  });
  $("simSide").querySelectorAll("button").forEach(b => b.onclick = () => { state.sim.side = b.dataset.side; renderSim(state.minute); });
  $("simQty").oninput = e => { const v = Math.round(+e.target.value); if (v > 0 && v <= 1e8) { state.sim.qty = v; renderSim(state.minute); } };
  $("simPresets").replaceChildren(...PRESETS.map(q => el("button", { type: "button", text: short(q).replace(" tr", "tr").replace(" N", "N"), onclick: () => { state.sim.qty = q; $("simQty").value = q; renderSim(state.minute); } })));
  $("simHelp").onclick = e => { e.preventDefault(); openGuide("g-sim"); };
  addEventListener("resize", () => { if (state.view === "phan-tich" && state.s) drawSimDay(state.minute); if (state.view === "xu-huong" && state.tr) renderTrends(); });
  document.querySelectorAll("#qTabs button").forEach(b => b.onclick = () => setMode(b.dataset.mode));
  $("prevMin").onclick = () => step(-1); $("nextMin").onclick = () => step(1);
  $("minuteSelect").onchange = e => selectMinute(e.target.value);
  $("daySelect").onchange = e => go({ day: e.target.value });
  document.querySelectorAll("#nav a").forEach(a => a.onclick = e => { e.preventDefault(); showView(a.dataset.view); scrollTo(0, 0); });
  $("themeBtn").onclick = () => $("look").showModal();
  buildLook();
  const sc = { sma: "var(--c-sma)", ema: "var(--c-ema)", bb: "var(--c-bb)", rsi: "var(--c-rsi)", macd: "var(--c-macd)" };
  document.querySelectorAll("[data-study]").forEach(b => {
    b.style.setProperty("--line", sc[b.dataset.study]);
    b.onclick = () => {
      const k = b.dataset.study; state.studies.has(k) ? state.studies.delete(k) : state.studies.add(k);
      b.setAttribute("aria-pressed", String(state.studies.has(k)));
      sizeChart(); chart.set(chartData()); renderStudies(state.minute);
    };
  });
  addEventListener("hashchange", () => {
    const d = state.day, s = state.symbol, v = state.view; readHash();
    if (state.day !== d || state.symbol !== s) go({ day: state.day, symbol: state.symbol, minute: state.follow ? "" : state.minute, view: state.view });
    else { if (state.view !== v) showView(state.view); if (!state.follow) selectMinute(state.minute, false); }
  });
  setTheme(document.documentElement.dataset.theme || "dark");
  tickClock(); setInterval(tickClock, 1000);
  readHash();
  (async () => {
    try { await loadOverview(state.day); await loadSession(!state.follow); showView(state.view); await poll(); }
    catch (e) { showError(e); }
    document.fonts?.ready.then(() => chart.draw());
    setInterval(poll, 15000);
  })();
}
document.addEventListener("DOMContentLoaded", init);
