"use strict";
/* Biểu đồ nhiều tầng dùng chung một trục phút của phiên HOSE.
   Trục: 09:00–11:29 | nghỉ trưa (nén) | 13:00–14:45. */
const SoChart = (() => {
  const toN = m => +m.slice(0, 2) * 60 + +m.slice(3, 5);
  const toM = n => String(Math.floor(n / 60)).padStart(2, "0") + ":" + String(n % 60).padStart(2, "0");
  const SLOTS = [];
  for (let n = toN("09:00"); n < toN("11:30"); n++) SLOTS.push(toM(n));
  for (let n = toN("13:00"); n <= toN("14:45"); n++) SLOTS.push(toM(n));
  const INDEX = Object.fromEntries(SLOTS.map((m, i) => [m, i]));
  const PM = INDEX["13:00"], GAP = 7;
  const VARS = { ink: "--text", ink2: "--text-2", ink3: "--text-3", rule: "--line-2", rule2: "--line", paper: "--panel-2",
    up: "--up", down: "--down", ref: "--ref", vol: "--c-vol", volHot: "--c-vol-hot", spread: "--c-spread", cursor: "--cursor",
    zone: "--c-zone", sma: "--c-sma", ema: "--c-ema", bb: "--c-bb", rsi: "--c-rsi", macd: "--c-macd", signal: "--c-signal", grid: "--grid", panel: "--panel", onCursor: "--on-cursor" };
  const C = {};
  function palette() {
    const cs = getComputedStyle(document.documentElement);
    for (const [k, v] of Object.entries(VARS)) C[k] = cs.getPropertyValue(v).trim() || "#888";
  }
  function alpha(col, a) {
    const m = /^#([0-9a-f]{6})$/i.exec(col);
    if (!m) return col;
    const n = parseInt(m[1], 16);
    return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
  }
  const FONT = '"Inter","Segoe UI",system-ui,sans-serif';
  const MONO = '"SP Mono",ui-monospace,Consolas,monospace';
  const fmt = (v, d = 0) => Number.isFinite(v) ? v.toLocaleString("vi-VN", { maximumFractionDigits: d, minimumFractionDigits: 0 }) : "—";
  const short = v => v >= 1e6 ? fmt(v / 1e6, 2) + " tr" : v >= 1e3 ? fmt(v / 1e3, 0) + " N" : fmt(v);

  function niceStep(range, target, base) {
    const raw = range / target;
    const mults = [1, 2, 4, 5, 10, 20, 40, 50, 100, 200, 500, 1000];
    for (const m of mults) if (base * m >= raw) return base * m;
    return base * 1000;
  }
  const tickOf = p => p < 10000 ? 10 : p < 50000 ? 50 : 100;

  class Chart {
    constructor(canvas, handlers) {
      this.c = canvas; this.h = handlers; this.d = null; this.hover = null; this.sel = null;
      this.layout = null;
      canvas.addEventListener("pointermove", e => this.move(e));
      canvas.addEventListener("pointerleave", () => { this.hover = null; this.draw(); this.h.onHover?.(null); });
      canvas.addEventListener("pointerdown", e => { const m = this.slotAt(e); if (m) { this.h.onSelect?.(m); } });
      new ResizeObserver(() => this.draw()).observe(canvas);
    }
    set(data) { this.d = data; this.draw(); }
    select(m) { this.sel = m; this.draw(); }
    slotAt(e) {
      const L = this.layout; if (!L) return null;
      const r = this.c.getBoundingClientRect();
      const x = e.clientX - r.left;
      if (x < L.left - 4 || x > L.right + 4) return null;
      let u = (x - L.left) / L.w - .5;
      let i = Math.round(u >= PM + GAP / 2 ? u - GAP : u);
      if (u > PM - 1 + .5 && u < PM + GAP - .5) i = u < PM - 1 + GAP / 2 ? PM - 1 : PM;
      i = Math.max(0, Math.min(SLOTS.length - 1, i));
      return SLOTS[i];
    }
    move(e) {
      const m = this.slotAt(e);
      if (e.pointerType === "touch" && e.buttons && m) this.h.onSelect?.(m);
      if (m !== this.hover) { this.hover = m; this.draw(); this.h.onHover?.(m); }
    }
    x(m) { const i = INDEX[m]; const L = this.layout; return L.left + (i + (i >= PM ? GAP : 0) + .5) * L.w; }

    draw() {
      const d = this.d, cv = this.c;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (!d || !W || !H) return;
      palette();
      const dpr = window.devicePixelRatio || 1;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      const g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, W, H);
      const narrow = W < 560;
      const left = narrow ? 46 : 62, right = W - (narrow ? 8 : 14);
      const w = (right - left) / (SLOTS.length + GAP);
      this.layout = { left, right, w };
      // Tầng
      // Mỗi thẻ (câu hỏi) có bộ tầng riêng; tầng null = co giãn chiếm phần còn lại.
      const st = d.studies, mode = d.mode || "gia", small = narrow ? 104 : 132;
      const flowOK = (d.flow || []).length > 0;
      let spec;
      if (mode === "chi-phi") spec = [["price", small], ["spread", null], ["cov", 40]];
      else if (mode === "cung-cau") spec = [["price", small], ["imb", null], ["depth", narrow ? 70 : 92], ...(flowOK ? [["flow", narrow ? 70 : 92]] : []), ["cov", 40]];
      else {
        spec = [["price", null], ["vol", narrow ? 60 : 84]];
        if (st.has("rsi")) spec.push(["rsi", narrow ? 64 : 80]);
        if (st.has("macd")) spec.push(["macd", narrow ? 64 : 80]);
        spec.push(["cov", 40]);
      }
      const gap = 18, axis = 22, top = 24;
      const fixedH = spec.reduce((acc, [, h]) => acc + (h || 0) + gap, 0);
      const flexH = Math.max(150, H - top - fixedH - axis);
      const panes = {};
      let y = top;
      for (const [k, h] of spec) { panes[k] = { y, h: h || flexH }; y += (h || flexH) + gap; }
      const bottom = y - gap;
      g.font = `12px ${FONT}`; g.textBaseline = "middle";

      // Vùng ATO/ATC + vạch nghỉ trưa
      const zone = (a, b, label) => {
        const x0 = this.x(a) - w / 2, x1 = this.x(b) + w / 2;
        g.fillStyle = C.zone; g.fillRect(x0, top - 20, x1 - x0, bottom - top + 20);
        g.fillStyle = C.ink3; g.font = `600 10px ${FONT}`; g.textAlign = "center";
        if (x1 - x0 > 22) g.fillText(label, (x0 + x1) / 2, top - 12);
        g.font = `12px ${FONT}`;
      };
      zone("09:00", "09:14", "ATO"); zone("14:30", "14:44", "ATC");
      const lx = left + (PM + GAP / 2) * w;
      g.strokeStyle = C.rule; g.lineWidth = 1;
      for (const dx of [-2, 2]) { g.beginPath(); g.moveTo(lx + dx, top - 4); g.lineTo(lx + dx, bottom); g.stroke(); }

      const paneLabel = (p, text, sub) => {
        g.textAlign = "left"; g.fillStyle = C.ink2; g.font = `600 11px ${FONT}`;
        g.fillText(text, left + 4, p.y + 7);
        if (sub) { const tw = g.measureText(text).width; g.font = `11px ${FONT}`; g.fillStyle = C.ink3; g.fillText(sub, left + 10 + tw, p.y + 7); }
        g.font = `12px ${FONT}`;
      };
      const hline = (yy, col = C.rule2, dash) => { g.strokeStyle = col; g.lineWidth = 1; if (dash) g.setLineDash(dash); g.beginPath(); g.moveTo(left, yy); g.lineTo(right, yy); g.stroke(); g.setLineDash([]); };
      const yLabel = (yy, text) => { g.textAlign = "right"; g.fillStyle = C.ink3; g.font = `11px ${FONT}`; g.fillText(text, left - 6, yy); g.font = `12px ${FONT}`; };

      // ---------- Giá
      const bars = d.bars, P = panes.price;
      const ov = [];
      if (d.ind) {
        if (st.has("sma")) ov.push([d.ind.sma, C.sma, []]);
        if (st.has("ema")) ov.push([d.ind.ema, C.ema, []]);
        if (st.has("bb")) ov.push([d.ind.upper, C.bb, [4, 3]], [d.ind.lower, C.bb, [4, 3]], ...(st.has("sma") ? [] : [[d.ind.sma, C.bb, [1, 3]]]));
      }
      if (bars.length) {
        let lo = Math.min(...bars.map(b => b[3])), hi = Math.max(...bars.map(b => b[2]));
        for (const [vals] of ov) for (const v of vals) if (Number.isFinite(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
        if (d.prevClose) { lo = Math.min(lo, d.prevClose); hi = Math.max(hi, d.prevClose); }
        const tk = tickOf((lo + hi) / 2);
        const step = niceStep(Math.max(hi - lo, tk), P.h < 200 ? 2 : narrow ? 4 : 5, tk);
        lo = Math.floor((lo - tk / 2) / step) * step; hi = Math.ceil((hi + tk / 2) / step) * step;
        if (hi === lo) hi = lo + step;
        const py = v => P.y + 14 + (hi - v) / (hi - lo) * (P.h - 20);
        for (let v = lo; v <= hi + 1e-9; v += step) { hline(py(v)); yLabel(py(v), fmt(v)); }
        if (d.prevClose) {
          hline(py(d.prevClose), C.ref, [5, 4]);
          g.textAlign = "right"; g.fillStyle = C.ref; g.font = `600 11px ${FONT}`;
          g.fillText(`${d.refLabel || "Đóng cửa " + d.prevLabel}: ${fmt(d.prevClose)}`, right - 2, py(d.prevClose) - 8);
          g.font = `12px ${FONT}`;
        }
        const bw = Math.max(1, Math.min(9, w * .66));
        for (const [m, o, h, l, c] of bars) {
          if (!(m in INDEX)) continue;
          const xx = this.x(m), col = c > o ? C.up : c < o ? C.down : C.ref;
          g.strokeStyle = col; g.lineWidth = 1;
          g.beginPath(); g.moveTo(Math.round(xx) + .5, py(h)); g.lineTo(Math.round(xx) + .5, py(l)); g.stroke();
          g.fillStyle = col;
          const y0 = py(Math.max(o, c)), y1 = py(Math.min(o, c));
          g.fillRect(xx - bw / 2, y0 - (y1 - y0 < 2 ? 1 : 0), Math.max(bw, h === l ? 4 : bw), Math.max(2.4, y1 - y0));
        }
        const times = bars.map(b => b[0]);
        for (const [vals, col, dash] of ov) this.trace(g, vals, times, py, col, dash);
        P.scale = py;
      } else {
        g.textAlign = "center"; g.fillStyle = C.ink3; g.font = `14px ${FONT}`;
        g.fillText("Chưa có nến 1 phút cho mã và ngày này", (left + right) / 2, P.y + P.h / 2); g.font = `12px ${FONT}`;
      }
      paneLabel(P, "Giá", "đồng · nến 1 phút");

      // ---------- Khối lượng
      const V = panes.vol;
      if (V) paneLabel(V, "Khối lượng", "cp");
      if (V && bars.length) {
        const cont = bars.filter(b => b[0] > "09:15" && b[0] < "14:30").map(b => b[5]);
        const cap = Math.max(1, ...(cont.length ? cont : bars.map(b => b[5]))) * 1.08;
        const vy = v => V.y + V.h - Math.min(v, cap) / cap * (V.h - 16);
        hline(V.y + V.h, C.rule);
        yLabel(V.y + 16, short(cap));
        const bw = Math.max(1, Math.min(9, w * .66));
        for (const b of bars) {
          if (!(b[0] in INDEX)) continue;
          const xx = this.x(b[0]), clipped = b[5] > cap;
          g.fillStyle = clipped ? C.volHot : alpha(b[4] >= b[1] ? C.up : C.down, .45);
          g.fillRect(xx - bw / 2, vy(b[5]), bw, V.y + V.h - vy(b[5]));
          if (clipped) {
            g.fillStyle = C.ink2; g.font = `600 10px ${FONT}`; g.textAlign = b[0] === "14:45" ? "right" : "left";
            g.fillText("▲ " + short(b[5]), xx + (b[0] === "14:45" ? 4 : 4), b[0] === "14:45" ? V.y + 9 : V.y + 22); g.font = `12px ${FONT}`;
          }
        }
      }

      // ---------- Spread
      const S = panes.spread, book = d.book;
      const spMed = (() => { const c = book.filter(r => Number.isFinite(r.spread) && ((r.m >= "09:15" && r.m < "11:30") || (r.m >= "13:00" && r.m < "14:30"))).map(r => r.spread).sort((a, b) => a - b); return c.length ? c[Math.floor(c.length / 2)] : null; })();
      if (S) paneLabel(S, "Chênh lệch mua–bán", spMed != null && !narrow ? `bps · vạch chấm = trung vị khớp liên tục ${fmt(spMed, 1)}` : "bps");
      const sp = book.filter(r => Number.isFinite(r.spread));
      if (S && sp.length) {
        const contSp = sp.filter(r => (r.m >= "09:15" && r.m < "11:30") || (r.m >= "13:00" && r.m < "14:30"));
        const vals = (contSp.length ? contSp : sp).map(r => r.spread).sort((a, b) => a - b);
        const top98 = vals[Math.floor((vals.length - 1) * .98)];
        const hiS = Math.max(top98 * 1.35, vals[0] * 1.8, 1);
        const sy = v => S.y + S.h - Math.min(v, hiS) / hiS * (S.h - 16);
        S.scale = sy;
        hline(S.y + S.h, C.rule); hline(sy(vals[Math.floor(vals.length / 2)]), C.rule2, [2, 3]);
        yLabel(sy(hiS * .9), fmt(hiS * .9, hiS < 20 ? 1 : 0)); yLabel(S.y + S.h - 4, "0");
        this.trace(g, sp.map(r => r.spread), sp.map(r => r.m), sy, C.spread, [], 1.6, true);
        g.font = `600 10px ${FONT}`; g.textAlign = "center";
        for (const r of sp) if (r.spread > hiS) { g.fillStyle = C.spread; g.fillText("▲", this.x(r.m), S.y + 16); }
        g.font = `12px ${FONT}`;
        for (const r of sp) if (Number.isFinite(r.ticksP75) && r.ticks > r.ticksP75 && r.depth < r.depthP25) {
          g.fillStyle = C.down; g.beginPath(); g.arc(this.x(r.m), sy(r.spread), 3, 0, 7); g.fill();
        }
      } else if (S) this.noBook(g, S, left, right);

      // ---------- Mất cân bằng
      const I = panes.imb;
      if (I) paneLabel(I, "Mất cân bằng 3 mức", "(chờ mua − chờ bán) ÷ tổng, %");
      const im = book.filter(r => Number.isFinite(r.imb));
      if (I && im.length) {
        const mid = I.y + 14 + (I.h - 14) / 2, half = (I.h - 16) / 2;
        I.scale = v => mid - v * half;
        hline(mid, C.rule);
        yLabel(I.y + 16, "+100"); yLabel(I.y + I.h - 2, "−100");
        const bw = Math.max(1, Math.min(9, w * .8));
        for (const r of im) {
          const hh = r.imb * half;
          g.fillStyle = alpha(r.imb >= 0 ? C.up : C.down, .6);
          g.fillRect(this.x(r.m) - bw / 2, hh >= 0 ? mid - hh : mid, bw, Math.max(.8, Math.abs(hh)));
        }
      } else if (I) this.noBook(g, I, left, right);

      // ---------- Lượng chờ 3 mức mỗi phía
      const Dp = panes.depth;
      if (Dp) {
        paneLabel(Dp, "Lượng chờ 3 mức", "cp · xanh = chờ mua, đỏ = chờ bán");
        const rows = book.filter(r => Number.isFinite(r.bq) && Number.isFinite(r.aq));
        if (rows.length) {
          const vals = rows.flatMap(r => [r.bq, r.aq]).sort((a, b) => a - b);
          const hiD = Math.max(1, vals[Math.floor((vals.length - 1) * .98)] * 1.1);
          const dy = v => Dp.y + Dp.h - Math.min(v, hiD) / hiD * (Dp.h - 16);
          hline(Dp.y + Dp.h, C.rule); yLabel(dy(hiD * .9), short(hiD * .9));
          this.trace(g, rows.map(r => r.bq), rows.map(r => r.m), dy, C.up, [], 1.4);
          this.trace(g, rows.map(r => r.aq), rows.map(r => r.m), dy, C.down, [], 1.4);
        } else this.noBook(g, Dp, left, right);
      }

      // ---------- Bên chủ động (từ từng lần khớp)
      const Fp = panes.flow;
      if (Fp) {
        paneLabel(Fp, "Khớp theo bên chủ động", "cp · trên = mua chủ động, dưới = bán chủ động");
        const fl = d.flow.filter(r => r[0] in INDEX && r[0] > "09:15" && r[0] < "14:30");
        const hiF = Math.max(1, ...fl.map(r => Math.max(r[2], r[3]))) * 1.05;
        const mid = Fp.y + 14 + (Fp.h - 14) / 2, half = (Fp.h - 16) / 2;
        hline(mid, C.rule);
        const bw = Math.max(1, Math.min(9, w * .7));
        for (const r of fl) {
          const xx = this.x(r[0]);
          g.fillStyle = alpha(C.up, .7); g.fillRect(xx - bw / 2, mid - r[2] / hiF * half, bw, r[2] / hiF * half);
          g.fillStyle = alpha(C.down, .7); g.fillRect(xx - bw / 2, mid, bw, r[3] / hiF * half);
        }
        yLabel(Fp.y + 18, short(hiF));
      }

      // ---------- RSI / MACD
      if (st.has("rsi") && d.ind && panes.rsi) {
        const R = panes.rsi; paneLabel(R, "RSI 14", "");
        const ry = v => R.y + 14 + (100 - v) / 100 * (R.h - 16);
        g.fillStyle = alpha(C.rsi, .08); g.fillRect(left, ry(70), right - left, ry(30) - ry(70));
        for (const v of [30, 70]) { hline(ry(v), C.rule); yLabel(ry(v), v); }
        this.trace(g, d.ind.rsi, bars.map(b => b[0]), ry, C.rsi);
      }
      if (st.has("macd") && d.ind && panes.macd) {
        const M = panes.macd; paneLabel(M, "MACD 12·26·9", "MACD · tín hiệu · histogram");
        const all = [...d.ind.macd, ...d.ind.signal, ...d.ind.hist].filter(Number.isFinite);
        const ext = Math.max(1e-9, ...all.map(Math.abs)) * 1.1;
        const my = v => M.y + 14 + (ext - v) / (2 * ext) * (M.h - 16);
        hline(my(0), C.rule); yLabel(my(0), "0");
        const bw = Math.max(1, Math.min(7, w * .6));
        d.ind.hist.forEach((v, i) => { if (!Number.isFinite(v)) return; g.fillStyle = alpha(v >= 0 ? C.up : C.down, .4); const xx = this.x(bars[i][0]); g.fillRect(xx - bw / 2, Math.min(my(v), my(0)), bw, Math.abs(my(v) - my(0))); });
        this.trace(g, d.ind.macd, bars.map(b => b[0]), my, C.macd);
        this.trace(g, d.ind.signal, bars.map(b => b[0]), my, C.signal, [4, 3]);
      }

      // ---------- Độ phủ dữ liệu
      const K = panes.cov;
      g.textAlign = "right"; g.fillStyle = C.ink3; g.font = `11px ${FONT}`;
      g.fillText("Nến", left - 6, K.y + 5); g.fillText("Sổ lệnh", left - 6, K.y + 18); g.fillText("Cảnh báo", left - 6, K.y + 31);
      const cw = Math.max(1, w);
      for (const [m, bar, bk, src] of d.coverage) {
        const xx = this.x(m) - cw / 2;
        g.fillStyle = bar ? alpha(C.ink3, .55) : C.rule2; g.fillRect(xx, K.y + 2, cw + .3, 6);
        if (bk === "ok") { g.fillStyle = alpha(src === "ban" ? C.bb : C.spread, .75); g.fillRect(xx, K.y + 15, cw + .3, 6); }
        else if (bk === "gap") { g.fillStyle = C.cursor; g.fillRect(xx, K.y + 15, cw + .3, 6); }
        else { g.fillStyle = C.rule2; g.fillRect(xx, K.y + 15, cw + .3, 6); }
      }
      g.fillStyle = C.rule2; g.fillRect(left, K.y + 28, right - left, 6);
      for (const a of d.alerts || []) {
        g.fillStyle = a.severity === "cao" ? C.down : C.ref;
        const x0 = this.x(a.start) - cw / 2, x1 = this.x(a.end) + cw / 2;
        g.fillRect(x0, K.y + 28, Math.max(2.5, x1 - x0), 6);
      }
      g.font = `12px ${FONT}`;

      // ---------- Trục thời gian
      const ticks = narrow ? ["09:00", "10:00", "11:00", "13:00", "14:00", "14:45"] : ["09:00", "09:15", "10:00", "10:30", "11:00", "11:29", "13:00", "13:30", "14:00", "14:30", "14:45"];
      g.textAlign = "center"; g.fillStyle = C.ink3; g.font = `11px ${FONT}`;
      let last = -99;
      for (const m of ticks) { const xx = this.x(m); if (xx - last < 34) continue; g.fillText(m === "11:29" ? "11:30" : m, xx, bottom + 13); last = xx; }

      // ---------- Con trỏ
      const vline = (m, col, wdt, dash) => {
        if (!m || !(m in INDEX)) return;
        const xx = Math.round(this.x(m)) + .5;
        g.strokeStyle = col; g.lineWidth = wdt; g.setLineDash(dash || []);
        g.beginPath(); g.moveTo(xx, top - 4); g.lineTo(xx, bottom); g.stroke(); g.setLineDash([]);
      };
      if (this.hover && this.hover !== this.sel) vline(this.hover, alpha(C.ink3, .8), 1, [2, 3]);
      vline(this.sel, C.cursor, 1.4);
      // Đánh dấu thời điểm đáng chú ý (do app.js chọn theo từng thẻ)
      for (const mk of d.marks || []) {
        const p = panes[mk.pane];
        if (!p || !p.scale || !(mk.m in INDEX) || !Number.isFinite(mk.v)) continue;
        const xx = this.x(mk.m), yy = p.scale(mk.v);
        g.strokeStyle = C.ink; g.lineWidth = 1.5; g.fillStyle = C.panel;
        g.beginPath(); g.arc(xx, yy, 4.5, 0, 7); g.fill(); g.stroke();
        g.font = `600 11px ${FONT}`;
        const tw = g.measureText(mk.text).width + 12, below = yy - p.y < 34;
        const bx = Math.max(left + 2, Math.min(right - tw - 2, xx - tw / 2)), by = below ? yy + 10 : yy - 30;
        g.fillStyle = alpha(C.panel, .92); g.strokeStyle = C.rule; g.lineWidth = 1;
        g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 20, 5) : g.rect(bx, by, tw, 20); g.fill(); g.stroke();
        g.fillStyle = C.ink; g.textAlign = "center"; g.fillText(mk.text, bx + tw / 2, by + 10.5);
      }
      if (this.sel && this.sel in INDEX) {
        const xx = this.x(this.sel); g.font = `700 11px ${FONT}`;
        const tw = g.measureText(this.sel).width + 10;
        const bx = Math.max(left, Math.min(right - tw, xx - tw / 2));
        g.fillStyle = C.cursor; g.fillRect(bx, bottom + 3, tw, 18);
        g.fillStyle = C.onCursor; g.textAlign = "center"; g.fillText(this.sel, bx + tw / 2, bottom + 12.5);
        if (P.scale) {
          const bar = bars.find(b => b[0] === this.sel);
          if (bar) { g.fillStyle = C.cursor; g.beginPath(); g.arc(xx, P.scale(bar[4]), 3.5, 0, 7); g.fill(); }
        }
      }
    }
    noBook(g, p, left, right) {
      g.fillStyle = C.grid; g.fillRect(left, p.y + 14, right - left, p.h - 14);
      g.textAlign = "center"; g.fillStyle = C.ink3; g.font = `12px ${FONT}`;
      g.fillText("Không có sổ lệnh ngày này", (left + right) / 2, p.y + p.h / 2 + 6);
    }
    trace(g, vals, times, sy, col, dash = [], width = 1.5, dots = false) {
      g.save(); g.strokeStyle = col; g.lineWidth = width; g.setLineDash(dash); g.lineJoin = "round";
      g.beginPath(); let prev = null;
      vals.forEach((v, i) => {
        const m = times[i];
        if (!Number.isFinite(v) || !(m in INDEX)) { prev = null; return; }
        const xx = this.x(m), yy = sy(v), idx = INDEX[m];
        if (prev === null || idx !== prev + 1) { g.moveTo(xx, yy); if (dots) g.fillRect?.call(g, xx - .8, yy - .8, 1.6, 1.6); }
        else g.lineTo(xx, yy);
        prev = idx;
      });
      g.stroke(); g.restore();
    }
  }
  return { Chart, SLOTS, INDEX, COLORS: C, palette, alpha };
})();
