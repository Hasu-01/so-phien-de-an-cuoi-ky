"use strict";
/* Mô phỏng lệnh "khớp ngay" đi qua sổ lệnh 3 mức. Cùng công thức với phan_tich.mo_phong (Python);
   test_du_lieu.py chạy đối chiếu hai bản. Không ngoại suy quá 3 mức giá. */
function moPhong(bids, asks, side, qty) {
  if (side !== "mua" && side !== "ban") throw Error("side");
  if (!Number.isInteger(qty) || qty <= 0) throw Error("qty");
  const book = side === "mua" ? asks : bids;
  let left = qty; const levels = [];
  for (const [price, avail] of book) {
    if (left <= 0) break;
    const take = Math.min(left, Math.trunc(avail));
    if (take > 0) { levels.push([price, take]); left -= take; }
  }
  const filled = qty - left;
  const out = { side, qty, filled, unfilled: left, levels, lotOk: qty % 100 === 0, vwap: null, mid: null, slipMid: null, slipBest: null, value: null };
  if (!filled) return out;
  const value = levels.reduce((s, [p, q]) => s + p * q, 0);
  out.value = value; out.vwap = value / filled;
  const best = book[0][0];
  out.slipBest = side === "mua" ? (out.vwap - best) / best * 1e4 : (best - out.vwap) / best * 1e4;
  if (bids.length && asks.length && asks[0][0] >= bids[0][0]) {
    out.mid = (bids[0][0] + asks[0][0]) / 2;
    out.slipMid = side === "mua" ? (out.vwap - out.mid) / out.mid * 1e4 : (out.mid - out.vwap) / out.mid * 1e4;
  }
  return out;
}
if (typeof module !== "undefined") module.exports = { moPhong };
