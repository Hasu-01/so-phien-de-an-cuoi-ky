"""Lớp logic tài chính của Sổ Phiên (thuần Python, không I/O, dễ kiểm thử).

1. mo_phong()      : mô phỏng một lệnh thị trường "khớp ngay" đi qua sổ lệnh 3 mức.
2. canh_bao()      : phát hiện quan sát bất thường trong phiên, mỗi quy tắc có cơ sở
                     (quy tắc nghiệp vụ HOSE hoặc thống kê cửa sổ trượt, không nhìn trước).
3. danh_gia()      : thống kê mô tả diễn biến sau cảnh báo để đánh giá quy tắc.
Mọi giá: đồng/cổ phiếu; khối lượng: cổ phiếu; bps = 1/10.000.
"""
from __future__ import annotations

import math
import statistics

LOT = 100  # lô chẵn HOSE


def vn(x, d=0):
    """Định dạng số kiểu Việt Nam: 1.234.567,8"""
    t = f"{abs(x):,.{d}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    return ("−" if x < 0 else "") + t


def tick_size(price: float) -> int:
    if price < 10000:
        return 10
    if price < 50000:
        return 50
    return 100


# --------------------------------------------------------------------------- 1. Mô phỏng
def mo_phong(bids, asks, side: str, qty: int):
    """Lệnh mua (side='mua') ăn dần phía bán từ giá thấp nhất; lệnh bán ăn phía mua từ giá cao nhất.

    Trả về dict: filled, unfilled, vwap, mid, slipMid (bps, chi phí so với giá giữa),
    slipBest (bps, phần phải trả thêm so với giá tốt nhất), value (đồng), levels [[giá, KL khớp]].
    Không ngoại suy quá 3 mức: phần vượt độ sâu được báo là chưa khớp.
    """
    if side not in ("mua", "ban"):
        raise ValueError("side phải là 'mua' hoặc 'ban'")
    if not isinstance(qty, int) or qty <= 0:
        raise ValueError("Khối lượng phải là số nguyên dương")
    book = asks if side == "mua" else bids
    left, fills = qty, []
    for price, avail in book:
        if left <= 0:
            break
        take = min(left, int(avail))
        if take > 0:
            fills.append([price, take])
            left -= take
    filled = qty - left
    out = dict(side=side, qty=qty, filled=filled, unfilled=left, levels=fills, lotOk=qty % LOT == 0,
               vwap=None, mid=None, slipMid=None, slipBest=None, value=None)
    if not filled:
        return out
    vwap = sum(p * q for p, q in fills) / filled
    out["vwap"] = vwap
    out["value"] = sum(p * q for p, q in fills)
    best = book[0][0]
    out["slipBest"] = (vwap - best) / best * 1e4 if side == "mua" else (best - vwap) / best * 1e4
    if bids and asks and asks[0][0] >= bids[0][0]:
        mid = (bids[0][0] + asks[0][0]) / 2
        out["mid"] = mid
        out["slipMid"] = (vwap - mid) / mid * 1e4 if side == "mua" else (mid - vwap) / mid * 1e4
    return out


# --------------------------------------------------------------------------- 2. Cảnh báo
WINDOW = 30          # số quan sát trượt phía trước (phút)
MIN_OBS = 20         # cần ít nhất 20 quan sát trước đó mới đánh giá
Z_IMB = 2.5          # ngưỡng z của mất cân bằng
Z_VOL = 3.0          # ngưỡng z bền vững của log khối lượng
JUMP_TICKS = 3       # giá đóng nến đổi ≥ 3 bước giá trong 1 phút
JUMP_RATIO = 3.0     # và ≥ 3 lần biên độ |Δ| trung bình (bước giá) của 30 nến trước

RULES = {
    "spread": dict(name="Spread giãn rộng",
                   basis="Spread tối thiểu trên HOSE là 1 bước giá. Từ 2 bước trở lên, chi phí mua rồi bán ngay tăng ít nhất gấp đôi. Báo khi kéo dài ≥ 2 phút liên tiếp, hoặc ngay khi ≥ 3 bước (mức cao). Chỉ xét giờ khớp liên tục."),
    "depth": dict(name="Độ sâu mỏng bất thường",
                  basis=f"Độ sâu 3 mức thấp hơn phân vị 10% của {WINDOW} phút có sổ ngay trước đó trong cùng phiên (cần ≥ {MIN_OBS} quan sát), kéo dài ≥ 2 phút; mức cao khi thấp hơn một nửa P10. Chỉ dùng dữ liệu quá khứ, không nhìn trước."),
    "imbalance": dict(name="Mất cân bằng đổi mạnh",
                      basis=f"z = (mất cân bằng − trung bình {WINDOW} phút trước) ÷ độ lệch chuẩn (sàn 0,05). |z| ≥ {Z_IMB} và duy trì tối thiểu 2 phút liên tiếp."),
    "volume": dict(name="Khối lượng đột biến",
                   basis=f"z bền vững của log(1+KL) so với {WINDOW} nến trước: (x − trung vị) ÷ (1,4826 × MAD). z ≥ {Z_VOL}. Không xét nến 09:15 (ATO) và 14:45 (ATC)."),
    "jump": dict(name="Giá đổi nhanh",
                 basis=f"Giá đóng nến thay đổi ≥ {JUMP_TICKS} bước giá so với nến liền trước VÀ ≥ {JUMP_RATIO:g} lần biên độ trung bình |Δ giá| của {WINDOW} nến trước (cần ≥ {MIN_OBS} nến). Ngưỡng theo biến động riêng của từng mã nên FPT (bước giá nhỏ so với giá) không bị báo quá dày."),
}


def _cont(m: str) -> bool:
    return ("09:15" <= m < "11:30") or ("13:00" <= m < "14:30")


def _mnum(m: str) -> int:
    return int(m[:2]) * 60 + int(m[3:5])


def _pctl(values, f):
    s = sorted(values)
    pos = (len(s) - 1) * f
    i = int(pos)
    return s[i] + (pos - i) * (s[min(i + 1, len(s) - 1)] - s[i])


def _hits(series):
    """series: list[(minute, value, severity, detail)] → gộp các phút liên tiếp thành sự kiện."""
    events = []
    for m, val, sev, det in series:
        if events and _mnum(m) - _mnum(events[-1]["end"]) == 1:
            e = events[-1]
            e["end"] = m
            e["minutes"] += 1
            if abs(val) > abs(e["peak"]):
                e.update(peak=val, peakAt=m, detail=det)
            if sev == "cao":
                e["severity"] = "cao"
        else:
            events.append(dict(start=m, end=m, minutes=1, peak=val, peakAt=m, severity=sev, detail=det))
    return events


def canh_bao(bars, book):
    """bars: [[m,o,h,l,c,v]]; book: [{m, spread, ticks, depth, imb, ...}] (ảnh cuối phút).

    Trả về danh sách cảnh báo đã gộp, sắp theo thời gian. Mỗi cảnh báo có type, start, end,
    minutes, severity ('cao'/'vừa'), peak, peakAt, detail (câu mô tả có số liệu).
    """
    out = []
    cont = [r for r in book if _cont(r["m"])]

    # 1. Spread ≥ 2 bước giá
    s = [(r["m"], r["ticks"], "cao" if r["ticks"] >= 3 else "vừa",
          f"spread {vn(r['ticks'], 0)} bước giá ({vn(r['spread'], 1)} bps)") for r in cont if r.get("ticks") and r["ticks"] >= 2 - 1e-9]
    out += [dict(type="spread", **e) for e in _hits(s) if e["minutes"] >= 2 or e["severity"] == "cao"]

    # 2. Độ sâu < P10 cửa sổ trượt
    d, hist = [], []
    for r in cont:
        if r.get("depth") is None:
            continue
        if len(hist) >= MIN_OBS:
            p10 = _pctl(hist[-WINDOW:], .10)
            if r["depth"] < p10:
                sev = "cao" if r["depth"] < .5 * p10 or (r.get("depthP25") and r["depth"] < r["depthP25"]) else "vừa"
                d.append((r["m"], -r["depth"], sev, f"độ sâu {vn(r['depth'])} cp, dưới P10 trượt {vn(p10)} cp"))
        hist.append(r["depth"])
    for e in _hits(d):
        if e["minutes"] < 2 and e["severity"] != "cao":
            continue
        e["peak"] = -e["peak"]
        out.append(dict(type="depth", **e))

    # 3. Mất cân bằng: z trượt, duy trì ≥ 2 phút
    z_list, hist = [], []
    for r in cont:
        if r.get("imb") is None:
            continue
        if len(hist) >= MIN_OBS:
            w = hist[-WINDOW:]
            mu, sd = statistics.fmean(w), max(statistics.pstdev(w), .05)
            z = (r["imb"] - mu) / sd
            if abs(z) >= Z_IMB:
                side = "dịch về phía mua" if r["imb"] > mu else "dịch về phía bán"
                sg = lambda x: ("+" if x > 0 else "") + vn(x, 1)
                z_list.append((r["m"], z, "cao" if abs(z) >= 3.5 else "vừa",
                               f"mất cân bằng {sg(r['imb'] * 100)}% so với TB 30 phút {sg(mu * 100)}% ({side}, z = {sg(z)})"))
        hist.append(r["imb"])
    out += [dict(type="imbalance", **e) for e in _hits(z_list) if e["minutes"] >= 2]

    # 4. Khối lượng đột biến (robust z trên log)
    v, hist = [], []
    for b in bars:
        m, vol = b[0], b[5]
        if not ("09:16" <= m <= "14:29"):
            continue
        x = math.log1p(vol)
        if len(hist) >= MIN_OBS:
            w = hist[-WINDOW:]
            med = statistics.median(w)
            mad = statistics.median(abs(t - med) for t in w) * 1.4826
            z = (x - med) / max(mad, .05)
            if z >= Z_VOL:
                v.append((m, z, "cao" if z >= 5 else "vừa",
                          f"KL {vn(vol)} cp, gấp {vn(vol / max(math.expm1(med), 1), 1)} lần trung vị 30 nến trước (z = {vn(z, 1)})"))
        hist.append(x)
    out += [dict(type="volume", **e) for e in _hits(v)]

    # 5. Giá đổi nhanh: ≥ 3 bước VÀ ≥ 3 lần biên độ trung bình 30 nến trước (biến động riêng của mã)
    j, hist = [], []
    for a, b in zip(bars, bars[1:]):
        if not (_cont(b[0]) and _cont(a[0])) or _mnum(b[0]) - _mnum(a[0]) != 1:
            continue
        t = tick_size(a[4])
        n = (b[4] - a[4]) / t
        if len(hist) >= MIN_OBS:
            avg = statistics.fmean(hist[-WINDOW:])
            ratio = abs(n) / max(avg, .5)
            if abs(n) >= JUMP_TICKS - 1e-9 and ratio >= JUMP_RATIO:
                j.append((b[0], n, "cao" if ratio >= 2 * JUMP_RATIO else "vừa",
                          f"giá đóng {'tăng' if n > 0 else 'giảm'} {vn(abs(n))} bước ({vn(a[4])} → {vn(b[4])} đ), gấp {vn(ratio, 1)} lần biên độ trung bình 30 nến trước"))
        hist.append(abs(n))
    out += [dict(type="jump", **e) for e in _hits(j)]

    for e in out:
        e["name"] = RULES[e["type"]]["name"]
    out.sort(key=lambda e: (e["start"], e["type"]))
    return out


# --------------------------------------------------------------------------- 3. Đánh giá
def danh_gia(sessions):
    """sessions: list[dict(bars, book, alerts)] của nhiều (ngày, mã).

    Với mỗi cảnh báo, đo trong 5 phút SAU thời điểm bắt đầu:
      - |thay đổi giá đóng| (bước giá) chia cho mức nền của CÙNG mã-ngày (trung bình mọi cửa sổ 5 phút);
      - spread trung bình 5 phút sau chia cho spread trung vị của cùng mã-ngày.
    Tỷ lệ > 1 nghĩa là sau cảnh báo biến động/chi phí cao hơn bình thường của chính mã đó.
    Chuẩn hóa theo mã-ngày để không trộn mức spread khác nhau giữa SSI, HPG, FPT.
    Đây là thống kê mô tả trên mẫu nhỏ, không phải kiểm định nhân quả hay tín hiệu giao dịch.
    """
    by = {k: dict(n=0, move=[], spread=[]) for k in RULES}
    n_sessions = 0
    for s in sessions:
        bars = {b[0]: b for b in s["bars"]}
        book = {r["m"]: r for r in s["book"]}
        mins = sorted(m for m in bars if _cont(m))
        pos = {m: i for i, m in enumerate(mins)}

        def fwd(m0):
            i = pos.get(m0)
            if i is None or i + 5 >= len(mins) or _mnum(mins[i + 5]) - _mnum(m0) != 5:
                return None, None
            a, b = bars[m0], bars[mins[i + 5]]
            sp = [book[m]["spread"] for m in mins[i + 1:i + 6] if m in book and book[m]["spread"] is not None]
            return abs(b[4] - a[4]) / tick_size(a[4]), (statistics.fmean(sp) if len(sp) >= 3 else None)

        base = [fwd(m) for m in mins]
        moves = [x for x, _ in base if x is not None]
        base_move = statistics.fmean(moves) if moves else None
        sps = [r["spread"] for r in s["book"] if _cont(r["m"]) and r["spread"] is not None]
        base_sp = statistics.median(sps) if sps else None
        if base_move or base_sp:
            n_sessions += 1
        for e in s["alerts"]:
            by[e["type"]]["n"] += 1
            mv, sp = fwd(e["start"])
            if mv is not None and base_move:
                by[e["type"]]["move"].append(mv / base_move)
            if sp is not None and base_sp:
                by[e["type"]]["spread"].append(sp / base_sp)
    def summ(xs):
        if not xs:
            return dict(n=0, mean=None, median=None, above=None)
        return dict(n=len(xs), mean=statistics.fmean(xs), median=statistics.median(xs), above=sum(1 for x in xs if x > 1) / len(xs))
    rows = [dict(type=k, name=RULES[k]["name"], n=v["n"], move=summ(v["move"]), spread=summ(v["spread"])) for k, v in by.items()]
    return dict(rows=rows, sessions=n_sessions)
