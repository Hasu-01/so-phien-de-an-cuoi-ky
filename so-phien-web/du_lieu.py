"""Lớp dữ liệu của web Sổ Phiên.

Chỉ đọc: nến 1 phút từ realtime/data/lich_su_1m/*.csv và sổ lệnh từ
realtime/data/so_phien.sqlite3 (kết nối read-only). Không gọi SSI, không cần
thông tin xác thực. Mọi giờ là giờ Việt Nam (UTC+7).
"""
from __future__ import annotations

import csv
import json
import math
import re
import sqlite3
import statistics
import threading
import unicodedata
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import phan_tich as PT

VN = timezone(timedelta(hours=7))
SYMBOLS = ("SSI", "HPG", "FPT")
NAMES = {"SSI": "CTCP Chứng khoán SSI", "HPG": "CTCP Tập đoàn Hòa Phát", "FPT": "CTCP FPT"}
WEEKDAYS = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật")


# ------------------------------------------------------------------ thời gian
def mnum(m: str) -> int:
    return int(m[:2]) * 60 + int(m[3:5])


def hhmm(n: int) -> str:
    return f"{n // 60:02d}:{n % 60:02d}"


# Trục thời gian phiên HOSE: sáng 09:00–11:29, chiều 13:00–14:45 (phút 14:45 là nến ATC).
SLOTS = [hhmm(n) for n in range(mnum("09:00"), mnum("11:30"))] + \
        [hhmm(n) for n in range(mnum("13:00"), mnum("14:46"))]


def phase(m: str) -> str:
    """Giai đoạn giao dịch của một phút (theo giờ, không theo dữ liệu)."""
    n = mnum(m)
    if n < mnum("09:15"):
        return "ato"
    if n < mnum("11:30"):
        return "sang"
    if n < mnum("13:00"):
        return "nghi"
    if n < mnum("14:30"):
        return "chieu"
    if n < mnum("14:45"):
        return "atc"
    return "dong"


def continuous(m: str) -> bool:
    return phase(m) in ("sang", "chieu")


def tick_size(price: float) -> int:
    """Bước giá cổ phiếu HOSE (đồng)."""
    if price < 10000:
        return 10
    if price < 50000:
        return 50
    return 100


# ------------------------------------------------------------------ định dạng
def vn_num(x, digits=0):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "—"
    s = f"{abs(x):,.{digits}f}".replace(",", "\0").replace(".", ",").replace("\0", ".")
    if digits:
        s = s.rstrip("0").rstrip(",")
    return ("−" if x < 0 and s.strip("0,.") else "") + s


def vn_pct(x, digits=2, sign=True):
    if x is None:
        return "—"
    if x != 0 and abs(x) < 0.005:
        return ("+" if x > 0 else "−") + "<0,01%" if sign else "<0,01%"
    s = vn_num(abs(x), digits)
    if not sign:
        return s + "%"
    return ("+" if x > 0 else "−" if x < 0 else "") + s + "%"


def dlabel(d: str) -> str:
    return f"{d[8:10]}/{d[5:7]}" if d else ""


# ------------------------------------------------------------------ CSV nến
def _plain(value):
    text = unicodedata.normalize("NFKD", (value or "").lower().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]", "", text)


def _local_time(value: str) -> datetime:
    s = value.strip().replace("/", "-").replace("Z", "+00:00")
    if re.match(r"^\d{2}-\d{2}-\d{4}", s):
        s = s[6:10] + "-" + s[3:5] + "-" + s[:2] + s[10:]
    if re.fullmatch(r"\d{10}|\d{13}", s):
        return datetime.fromtimestamp(int(s) / (1000 if len(s) == 13 else 1), VN)
    if len(s) <= 10:
        raise ValueError("Thiếu giờ")
    t = datetime.fromisoformat(s)
    return t.astimezone(VN) if t.tzinfo else t.replace(tzinfo=VN)


def read_csv(path: Path):
    """Trả về (danh sách (ngày, phút, [o,h,l,c,v]) theo thứ tự file, số dòng bỏ qua)."""
    out, skipped = [], 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        first = f.readline()
        f.seek(0)
        reader = csv.DictReader(f, delimiter=";" if first.count(";") > first.count(",") else ",")
        keys = {_plain(k): k for k in reader.fieldnames or []}

        def column(*names):
            return next((keys[n] for n in names if n in keys), None)

        prices = [column(*c) for c in [
            ("open", "openprice", "giamocua", "o"), ("high", "highest", "highprice", "giacaonhat", "h"),
            ("low", "lowest", "lowprice", "giathapnhat", "l"), ("close", "closeprice", "giadongcua", "c"),
            ("volume", "totalvolume", "matchvolume", "totalvol", "tradingvolume", "khoiluong", "vol", "v")]]
        stamp = column("datetime", "tradingdatetime", "timestamp", "thoigian", "tradingdate", "date", "ngay")
        clock = column("tradingtime", "time", "gio", "minute", "phut")
        if not all(prices) or not (stamp or clock):
            raise ValueError("Thiếu cột bắt buộc")
        for row in reader:
            try:
                value = (row.get(stamp) or "").strip() if stamp else ""
                tm = (row.get(clock) or "").strip() if clock else ""
                if not value or (len(value) == 10 and ":" in tm):
                    value = (value + " " + tm).strip() if len(tm) < 16 else tm
                t = _local_time(value)
                o, h, l, c, v = [float(row[k]) for k in prices]
                if not all(map(math.isfinite, (o, h, l, c, v))) or not (0 < l <= min(o, c) <= max(o, c) <= h and v >= 0):
                    raise ValueError()
                out.append((t.date().isoformat(), t.strftime("%H:%M"), [o, h, l, c, v]))
            except (TypeError, ValueError, OverflowError, OSError, KeyError):
                skipped += 1
    return out, skipped


def _file_order(p: Path):
    # Tên do lay_lich_su_1m.py đặt: MÃ_TỪNGÀY_ĐẾNNGÀY_HHMM.csv → lần tải sau đứng sau.
    m = re.search(r"_(\d{8})_(\d{8})_(\d{4})$", p.stem)
    return (1, m.group(2), m.group(3), p.name) if m else (0, "", "", p.name)


class CandleStore:
    """Gộp mọi CSV của một mã, khử trùng theo (ngày, phút).

    Quy tắc: một phút chỉ giữ một nến. Khi hai lần tải trả cùng phút, giữ bản của
    lần tải sau (theo ngày-giờ trong tên file). Dòng trùng y hệt không được cộng
    thêm khối lượng; dòng trùng phút nhưng khác giá trị được ghi vào `conflicts`.
    """

    def __init__(self, folder: Path):
        self.folder = folder
        self.lock = threading.Lock()
        self.cache = {}

    def load(self, symbol: str):
        files = sorted(self.folder.glob(symbol + "_*.csv"), key=_file_order)
        sig = tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in files)
        with self.lock:
            hit = self.cache.get(symbol)
            if hit and hit["sig"] == sig:
                return hit
            rows, src, conflicts, info = {}, {}, [], []
            raw = exact = 0
            for p in files:
                try:
                    batch, skipped = read_csv(p)
                except (ValueError, OSError, csv.Error, UnicodeDecodeError) as exc:
                    info.append(dict(file=p.name, rows=0, skipped=0, error=str(exc) or "Không đọc được"))
                    continue
                raw += len(batch)
                days = sorted({d for d, _, _ in batch})
                info.append(dict(file=p.name, rows=len(batch), skipped=skipped,
                                 first=days[0] if days else None, last=days[-1] if days else None))
                for d, m, v in batch:
                    key = (d, m)
                    if key in rows:
                        if rows[key] == v:
                            exact += 1
                        else:
                            conflicts.append(dict(day=d, minute=m, kept=v, keptFile=p.name,
                                                  dropped=rows[key], droppedFile=src[key]))
                    rows[key] = v
                    src[key] = p.name
            by_day = {}
            for (d, m), v in rows.items():
                by_day.setdefault(d, []).append([m, *v])
            for d in by_day:
                by_day[d].sort(key=lambda r: r[0])
            result = dict(sig=sig, by_day=by_day, src=src, conflicts=conflicts, files=info,
                          raw=raw, exact=exact, unique=len(rows))
            self.cache[symbol] = result
            return result


# ------------------------------------------------------------------ SQLite
def connect_ro(db_path: Path):
    con = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    return con


def connect_all(own: Path, extra: Path):
    """Kết nối chỉ đọc gộp hai nguồn sổ lệnh.

    minh = so_phien.sqlite3 (bộ thu của mình), ban = so_phien_ban.sqlite3 (dữ liệu bổ sung).
    Tạo các view tạm cùng tên bảng (frames, minutes, runs, events) để mọi truy vấn dùng lại được.
    Ưu tiên: phút nào 'minh' có ảnh sổ lệnh thì giữ của mình; chỉ phút thiếu mới lấy của 'ban'.
    """
    have_own, have_extra = own.is_file(), extra.is_file()
    if not have_own and not have_extra:
        return None
    con = sqlite3.connect(":memory:", uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    cols = "id,run,day,part,symbol,source_time,event_time,received_at,raw,bids,asks,spread,depth,imbalance,quality,usable"
    parts = {k: [] for k in ("frames", "runs", "events", "minutes")}
    for alias, path, ok in (("minh", own, have_own), ("ban", extra, have_extra)):
        if not ok:
            continue
        con.execute("ATTACH DATABASE ? AS " + alias, (path.resolve().as_uri() + "?mode=ro",))
        parts["frames"].append(f"SELECT {cols},'{alias}' AS nguon FROM {alias}.frames")
        parts["runs"].append(f"SELECT id,day,part,opened,seen,closed,reason,'{alias}' AS nguon FROM {alias}.runs")
        parts["events"].append(f"SELECT id,day,at,part,note,'{alias}' AS nguon FROM {alias}.events")
    if have_own:
        parts["minutes"].append("SELECT day,symbol,minute,id,'minh' AS nguon FROM minh.minutes")
    if have_extra:
        cond = (" WHERE NOT EXISTS (SELECT 1 FROM minh.minutes o WHERE o.day=b.day AND o.symbol=b.symbol AND o.minute=b.minute)"
                if have_own else "")
        parts["minutes"].append("SELECT b.day,b.symbol,b.minute,b.id,'ban' AS nguon FROM ban.minutes b" + cond)
    for name, sqls in parts.items():
        con.execute(f"CREATE TEMP VIEW {name} AS " + " UNION ALL ".join(sqls))
    if have_extra:
        con.execute("CREATE TEMP VIEW tham_chieu AS SELECT * FROM ban.tham_chieu")
        con.execute("CREATE TEMP VIEW khop_phut AS SELECT * FROM ban.khop_phut")
        has_daily = con.execute("SELECT 1 FROM ban.sqlite_master WHERE name='gia_ngay'").fetchone()
        con.execute("CREATE TEMP VIEW gia_ngay AS SELECT * FROM ban.gia_ngay" if has_daily else
                    "CREATE TEMP TABLE gia_ngay(date TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume INTEGER,value REAL)")
    else:
        con.execute("CREATE TEMP TABLE tham_chieu(day TEXT,symbol TEXT,ref REAL,ceiling REAL,floor REAL)")
        con.execute("CREATE TEMP TABLE gia_ngay(date TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume INTEGER,value REAL)")
        con.execute("CREATE TEMP TABLE khop_phut(day TEXT,symbol TEXT,minute TEXT,n INTEGER,vol INTEGER,buy INTEGER,sell INTEGER,unk INTEGER,first REAL,last REAL,high REAL,low REAL,value REAL)")
    return con


def percentile(values, fraction):
    ordered = sorted(values)
    pos = (len(ordered) - 1) * fraction
    i = int(pos)
    return ordered[i] + (pos - i) * (ordered[min(i + 1, len(ordered) - 1)] - ordered[i])


def read_holidays(path: Path):
    out = set()
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            v = line.partition("#")[0].strip()
            if v:
                try:
                    out.add(date.fromisoformat(v).isoformat())
                except ValueError:
                    pass
    return out


# ------------------------------------------------------------------ mô hình
class Model:
    def __init__(self, realtime: Path):
        self.realtime = realtime
        self.data = realtime / "data"
        self.db = self.data / "so_phien.sqlite3"
        self.extra = self.data / "so_phien_ban.sqlite3"
        self.refs = {}
        self.daily = {}
        self.candles = CandleStore(self.data / "lich_su_1m")

    def has_book(self):
        return self.db.is_file() or self.extra.is_file()

    def connect(self):
        return connect_all(self.db, self.extra)

    def _load_refs(self, con):
        self.refs = {(r["day"], r["symbol"]): (r["ref"], r["ceiling"], r["floor"])
                     for r in con.execute("SELECT day,symbol,ref,ceiling,floor FROM tham_chieu")}
        self.daily = {}
        for r in con.execute("SELECT date,symbol,close,volume FROM gia_ngay ORDER BY date"):
            self.daily.setdefault(r["symbol"], []).append((r["date"], r["close"], r["volume"]))

    # ---------- sổ lệnh
    def _book_days(self, con):
        out = {}
        for r in con.execute("SELECT day,symbol,COUNT(*) n,MIN(minute) a,MAX(minute) b FROM minutes GROUP BY day,symbol"):
            out.setdefault(r["day"], {})[r["symbol"]] = dict(n=r["n"], first=r["a"], last=r["b"])
        return out

    def _book_series(self, con, day, symbol):
        rows = con.execute("""SELECT m.minute,f.id,f.received_at,f.source_time,f.bids,f.asks,f.spread,
                f.depth,f.imbalance,f.quality,f.part,m.nguon FROM minutes m JOIN frames f ON f.id=m.id
                WHERE m.day=? AND m.symbol=? ORDER BY m.minute""", (day, symbol)).fetchall()
        counts = {r[0]: (r[1], r[2]) for r in con.execute(
            """SELECT substr(received_at,12,5),COUNT(*),SUM(usable) FROM frames
               WHERE day=? AND symbol=? GROUP BY 1""", (day, symbol))}
        # Mốc đối chiếu: cùng mã, cùng phút, tối đa 10 ngày có sổ trước đó (giữ logic bộ thu).
        # Mốc lịch sử: spread đo bằng SỐ BƯỚC GIÁ (không dùng bps, vì bps đổi theo mức giá giữa các ngày
        # dù spread vẫn 1 bước), độ sâu đo bằng cổ phiếu.
        hist = {}
        for m, hb, ha, dp in con.execute("""SELECT m.minute,f.bids,f.asks,f.depth FROM minutes m JOIN frames f ON f.id=m.id
                WHERE m.symbol=? AND m.day IN (SELECT DISTINCT day FROM minutes WHERE symbol=? AND day<?
                ORDER BY day DESC LIMIT 10) AND f.spread IS NOT NULL AND f.depth IS NOT NULL""",
                                         (symbol, symbol, day)):
            b0, a0 = json.loads(hb)[0][0], json.loads(ha)[0][0]
            hist.setdefault(m, []).append(((a0 - b0) / tick_size((a0 + b0) / 2), dp))
        out = []
        for r in rows:
            bids = json.loads(r["bids"])[:3]
            asks = json.loads(r["asks"])[:3]
            bq = sum(q for _, q in bids) if len(bids) >= 3 else None
            aq = sum(q for _, q in asks) if len(asks) >= 3 else None
            spread_vnd = ticks = None
            if bids and asks and asks[0][0] >= bids[0][0]:
                spread_vnd = asks[0][0] - bids[0][0]
                ticks = round(spread_vnd / tick_size((asks[0][0] + bids[0][0]) / 2), 2)
            n, used = counts.get(r["minute"], (0, 0))
            h = hist.get(r["minute"], [])
            item = dict(m=r["minute"], id=r["id"], t=r["received_at"][11:23], src=r["source_time"],
                        b=bids, a=asks, bq=bq, aq=aq, spread=r["spread"], spreadVnd=spread_vnd, ticks=ticks,
                        depth=r["depth"], imb=r["imbalance"], q=r["quality"] or "", frames=n, used=used or 0, nguon=r["nguon"],
                        baseN=len(h))
            if len(h) >= 5:
                item["ticksP75"] = percentile([t for t, _ in h], .75)
                item["depthP25"] = percentile([d for _, d in h], .25)
            out.append(item)
        return out

    def _runs(self, con, day):
        runs = [dict(r) for r in con.execute(
            "SELECT id,part,opened,seen,closed,reason,nguon FROM runs WHERE day=? ORDER BY nguon DESC,id", (day,))]
        frames = {r[0]: r[1] for r in con.execute("SELECT run,COUNT(*) FROM frames WHERE day=? GROUP BY run", (day,))}
        for r in runs:
            r["frames"] = frames.get(r["id"], 0)
        events = [dict(r) for r in con.execute("SELECT at,part,note,nguon FROM events WHERE day=? ORDER BY at,id", (day,))]
        drops, lost = [], None
        for e in events:
            if e["nguon"] != "minh":
                continue
            if e["note"].startswith("Mất kết nối"):
                lost = e["at"]
            elif lost and e["note"].startswith("Đã nhận và ghi"):
                drops.append(dict(lost=lost[11:23], back=e["at"][11:23],
                                  seconds=round((datetime.fromisoformat(e["at"]) - datetime.fromisoformat(lost)).total_seconds(), 1)))
                lost = None
        return runs, events, drops

    def status(self, con):
        if not self.db.is_file():
            return dict(live=False, day=None, text="Xem lại dữ liệu đã lưu")
        r = con.execute("SELECT day,part,seen,closed FROM minh.runs ORDER BY id DESC LIMIT 1").fetchone()
        if r and r["seen"] and not r["closed"]:
            age = (datetime.now(VN) - datetime.fromisoformat(r["seen"])).total_seconds()
            if abs(age) < 30:
                return dict(live=True, day=r["day"], text=f"Bộ thu đang chạy · phiên {r['part'].lower()}")
        return dict(live=False, day=None, text="Xem lại dữ liệu đã lưu")

    # ---------- tổng quan ngày
    def days(self):
        holidays = read_holidays(self.realtime / "ngay_nghi.txt")
        book, status = {}, dict(live=False, text="Chưa có SQLite sổ lệnh")
        warnings = []
        if self.has_book():
            try:
                with closing(self.connect()) as con:
                    book = self._book_days(con)
                    status = self.status(con)
                    self._load_refs(con)
            except sqlite3.Error as exc:
                warnings.append("Không đọc được SQLite: " + str(exc))
        candle = {s: self.candles.load(s) for s in SYMBOLS}
        all_days = set(book)
        for s in SYMBOLS:
            all_days |= set(candle[s]["by_day"])
        out = []
        for d in sorted(all_days, reverse=True):
            item = dict(day=d, weekday=WEEKDAYS[date.fromisoformat(d).weekday()], symbols={})
            for s in SYMBOLS:
                bars = candle[s]["by_day"].get(d, [])
                bk = book.get(d, {}).get(s)
                item["symbols"][s] = dict(bars=len(bars), lastBar=bars[-1][0] if bars else None,
                                          book=bk["n"] if bk else 0, bookFirst=bk["first"] if bk else None,
                                          bookLast=bk["last"] if bk else None)
            out.append(item)
        if out:
            lo, hi = date.fromisoformat(out[-1]["day"]), date.fromisoformat(out[0]["day"])
            hol = sorted(h for h in holidays if lo.isoformat() <= h <= hi.isoformat()
                         and date.fromisoformat(h).weekday() < 5 and h not in all_days)
        else:
            hol = []
        return out, hol, status, warnings, candle

    @staticmethod
    def coverage_label(item):
        """Nhãn độ phủ cho một ngày: đủ / một phần / không có sổ lệnh."""
        best = max(v["book"] for v in item["symbols"].values())
        if best == 0:
            return "none"
        first = min((v["bookFirst"] for v in item["symbols"].values() if v["bookFirst"]), default="99:99")
        return "full" if best >= 250 and first <= "09:01" else "partial"

    def overview(self, day=""):
        days, holidays, status, warnings, candle = self.days()
        for item in days:
            item["coverage"] = self.coverage_label(item)
        if not day:
            day = status.get("day") or (days[0]["day"] if days else "")
        board = [self._board_row(s, day, candle[s]) for s in SYMBOLS]
        board_book = {}
        if self.has_book():
            try:
                with closing(self.connect()) as con:
                    for s in SYMBOLS:
                        board_book[s] = self._book_series(con, day, s)
            except sqlite3.Error as exc:
                warnings.append("Không đọc được sổ lệnh: " + str(exc))
        for row in board:
            series = board_book.get(row["symbol"], [])
            row.update(book_stats(series))
            last = series[-1] if series else None
            row["lastBook"] = None if not last else dict(m=last["m"], t=last["t"], bid=last["b"][0][0] if last["b"] else None,
                                                         ask=last["a"][0][0] if last["a"] else None,
                                                         spread=last["spread"], imb=last["imb"])
            row["bookSpark"] = [[r["m"], r["spread"], r["imb"]] for r in series]
        market = None
        vn = [x for x in self.daily.get("VNINDEX", []) if x[0] <= day]
        if vn and vn[-1][0] == day and len(vn) >= 2:
            market = dict(name="VN-Index", close=vn[-1][1], prevClose=vn[-2][1], prevDay=vn[-2][0],
                          chg=(vn[-1][1] - vn[-2][1]) / vn[-2][1] * 100, volume=vn[-1][2])
        hl = highlights(board)
        if market:
            hl.insert(0, dict(symbol="VNINDEX", kind="market",
                              text=f"VN-Index đóng {vn_num(market['close'], 2)} điểm, {vn_pct(market['chg'])} so với phiên {dlabel(market['prevDay'])}: bối cảnh chung của thị trường."))
        return dict(day=day, days=days, holidays=holidays, status=status, warnings=warnings, market=market,
                    board=board, highlights=hl, generatedAt=datetime.now(VN).isoformat(timespec="seconds"))

    def _board_row(self, symbol, day, cs):
        by_day = cs["by_day"]
        bars = by_day.get(day, [])
        row = dict(symbol=symbol, name=NAMES[symbol], bars=len(bars))
        prior = sorted(d for d in by_day if d < day)
        prev = prior[-1] if prior else None
        prev_bars = by_day.get(prev, []) if prev else []
        row["prevDay"] = prev
        row["prevClose"] = prev_bars[-1][4] if prev_bars and prev_bars[-1][0] == "14:45" else None
        ref = self.refs.get((day, symbol))
        row["ref"], row["ceiling"], row["floor"] = ref if ref else (None, None, None)
        row["prevCloseNote"] = (None if row["prevClose"] is not None else
                                "Không có phiên trước trong dữ liệu" if not prev else
                                f"Phiên {dlabel(prev)} thiếu nến 14:45")
        if not bars:
            return row
        o = bars[0][1]
        c = bars[-1][4]
        hi = max(bars, key=lambda r: r[2])
        lo = min(bars, key=lambda r: r[3])
        vol = sum(r[5] for r in bars)
        row.update(open=o, openMinute=bars[0][0], close=c, closeMinute=bars[-1][0], final=bars[-1][0] == "14:45",
                   high=hi[2], highMinute=hi[0], low=lo[3], lowMinute=lo[0], volume=vol,
                   chgOpen=(c - o) / o * 100,
                   chgPrev=(c - row["prevClose"]) / row["prevClose"] * 100 if row["prevClose"] else None,
                   chgRef=(c - row["ref"]) / row["ref"] * 100 if row["ref"] else None,
                   spark=[[r[0], r[4]] for r in bars], tick=tick_size(c))
        # Khối lượng so với trung bình tối đa 5 phiên đầy đủ trước đó (đủ nến 14:45).
        full_prior = [d for d in prior if by_day[d] and by_day[d][-1][0] == "14:45" and len(by_day[d]) >= 200][-5:]
        if full_prior and row["final"]:
            avg = statistics.mean(sum(r[5] for r in by_day[d]) for d in full_prior)
            row.update(volAvg=avg, volAvgDays=len(full_prior), volRatio=vol / avg if avg else None)
        # Bối cảnh dài hạn từ giá ngày (gia_ngay.csv): TB khối lượng 20 phiên trước ngày đang xem
        hist = [v for d, _, v in self.daily.get(symbol, []) if d < day and v]
        if len(hist) >= 20 and row["final"]:
            avg20 = statistics.mean(hist[-20:])
            row.update(vol20=avg20, vol20Ratio=vol / avg20 if avg20 else None)
        return row

    # ---------- chi tiết phiên
    def session(self, symbol, day):
        cs = self.candles.load(symbol)
        bars = cs["by_day"].get(day, [])
        book, runs, events, drops = [], [], [], []
        warnings, first_frame, flow = [], None, []
        if self.has_book():
            try:
                with closing(self.connect()) as con:
                    self._load_refs(con)
                    flow = [list(r) for r in con.execute(
                        "SELECT minute,vol,buy,sell,unk,n FROM khop_phut WHERE day=? AND symbol=? ORDER BY minute", (day, symbol))]
                    book = self._book_series(con, day, symbol)
                    runs, events, drops = self._runs(con, day)
                    ff = con.execute("SELECT MIN(received_at) FROM frames WHERE day=? AND symbol=? AND usable=1",
                                     (day, symbol)).fetchone()[0]
                    first_frame = ff[11:19] if ff else None
            except sqlite3.Error as exc:
                warnings.append("Không đọc được SQLite: " + str(exc))
        else:
            warnings.append("Chưa có SQLite sổ lệnh (so_phien.sqlite3 hoặc so_phien_ban.sqlite3).")
        coverage = slot_coverage(bars, book, runs)
        day_files = sorted({cs["src"][(day, b[0])] for b in bars})
        day_conf = [c for c in cs["conflicts"] if c["day"] == day]
        row = self._board_row(symbol, day, cs)
        alerts = PT.canh_bao(bars, book)
        summary = summarize(symbol, day, row, bars, book, runs, coverage, first_frame, flow)
        return dict(symbol=symbol, name=NAMES[symbol], day=day, firstFrame=first_frame, flow=flow,
                    sources=sorted({r["nguon"] for r in book}), weekday=WEEKDAYS[date.fromisoformat(day).weekday()] if day else "",
                    quote=row, bars=bars, book=book, runs=[{k: v for k, v in r.items() if k != "id"} for r in runs],
                    drops=drops, events=[dict(at=e["at"][11:19], part=e["part"], note=e["note"]) for e in events],
                    coverage=coverage, summary=summary, warnings=warnings, alerts=alerts,
                    rules={k: dict(name=v["name"], basis=v["basis"]) for k, v in PT.RULES.items()},
                    provenance=dict(files=day_files, conflicts=day_conf, bars=len(bars), bookMinutes=len(book),
                                    bookBySource={k: sum(1 for r in book if r["nguon"] == k) for k in ("minh", "ban")}),
                    generatedAt=datetime.now(VN).isoformat(timespec="seconds"))

    def trends(self):
        """Tổng hợp nhiều phiên: chỉ số theo ngày, hồ sơ trong ngày, độ phủ, cảnh báo và đánh giá."""
        days, holidays, _, _, candle = self.days()
        sig = (tuple(candle[s]["sig"] for s in SYMBOLS),
               self.db.stat().st_mtime_ns if self.db.is_file() else 0,
               self.extra.stat().st_mtime_ns if self.extra.is_file() else 0)
        if getattr(self, "_trend_cache", (None,))[0] == sig:
            return self._trend_cache[1]
        day_list = sorted(d["day"] for d in days)
        daily, profile, heat, sess = {s: [] for s in SYMBOLS}, {}, {}, []
        for s in SYMBOLS:
            acc = {}
            heat[s] = []
            for d in day_list:
                x = self.session(s, d)
                q, book, bars = x["quote"], x["book"], x["bars"]
                st = book_stats(book)
                depths = [r["depth"] for r in book if continuous(r["m"]) and r["depth"] is not None]
                cnt = {}
                for a in x["alerts"]:
                    cnt[a["type"]] = cnt.get(a["type"], 0) + 1
                daily[s].append(dict(day=d, close=q.get("close"), chgPrev=q.get("chgPrev"), chgOpen=q.get("chgOpen"), chgRef=q.get("chgRef"),
                                     sources=x.get("sources", []),
                                     volume=q.get("volume"), bars=len(bars), book=len(book), bookCont=st["bookCont"],
                                     spreadMedian=st["spreadMedian"], oneTickShare=st["oneTickShare"], imbMedian=st["imbMedian"],
                                     depthMedian=statistics.median(depths) if depths else None,
                                     rangePct=(q["high"] - q["low"]) / q["low"] * 100 if q.get("low") else None,
                                     alerts=cnt, alertTotal=len(x["alerts"])))
                heat[s].append(dict(day=d, cells="".join(("o" if c[3] == "minh" else "f") if c[2] == "ok" else "g" if c[2] == "gap" else ("b" if c[1] else ".") for c in x["coverage"])))
                for r in book:
                    if continuous(r["m"]) and r["spread"] is not None:
                        a = acc.setdefault(r["m"], dict(sp=[], dp=[], im=[]))
                        a["sp"].append(r["spread"])
                        if r["depth"] is not None:
                            a["dp"].append(r["depth"])
                        if r["imb"] is not None:
                            a["im"].append(r["imb"])
                sess.append(dict(bars=bars, book=book, alerts=x["alerts"]))
            profile[s] = [dict(m=m, n=len(a["sp"]), spread=statistics.fmean(a["sp"]),
                               depth=statistics.median(a["dp"]) if a["dp"] else None,
                               imb=statistics.fmean(a["im"]) if a["im"] else None) for m, a in sorted(acc.items())]
        book_days = sorted({r["day"] for s in SYMBOLS for r in daily[s] if r["book"]})
        out = dict(days=day_list, holidays=holidays, daily=daily, profile=profile, heat=heat,
                   evaluation=PT.danh_gia(sess), bookDays=book_days, slots=SLOTS,
                   rules={k: dict(name=v["name"], basis=v["basis"]) for k, v in PT.RULES.items()},
                   generatedAt=datetime.now(VN).isoformat(timespec="seconds"))
        self._trend_cache = (sig, out)
        return out

    def frame(self, fid: int):
        with closing(self.connect()) as con:
            r = con.execute("SELECT id,run,day,part,symbol,source_time,event_time,received_at,raw,bids,asks,spread,depth,imbalance,quality,usable,nguon FROM frames WHERE id=?", (fid,)).fetchone()
            return dict(r) if r else None

    def diagnostics(self):
        out = dict(csv={}, db=None)
        for s in SYMBOLS:
            cs = self.candles.load(s)
            out["csv"][s] = dict(files=cs["files"], raw=cs["raw"], exact=cs["exact"], unique=cs["unique"],
                                 conflicts=len(cs["conflicts"]), conflictSample=cs["conflicts"][:5])
        if self.has_book():
            with closing(self.connect()) as con:
                def src_stats(alias, path):
                    if not path.is_file():
                        return None
                    return dict(file=path.name, size=path.stat().st_size,
                                frames=con.execute(f"SELECT COUNT(*) FROM {alias}.frames").fetchone()[0],
                                usable=con.execute(f"SELECT COALESCE(SUM(usable),0) FROM {alias}.frames").fetchone()[0],
                                minutes=con.execute(f"SELECT COUNT(*) FROM {alias}.minutes").fetchone()[0],
                                quality=[dict(q=r[0] or "hợp lệ", usable=r[1], n=r[2]) for r in con.execute(
                                    f"SELECT quality,usable,COUNT(*) FROM {alias}.frames GROUP BY 1,2 ORDER BY 3 DESC")])
                own, extra = src_stats("minh", self.db), src_stats("ban", self.extra)
                out["db"] = own or extra
                out["sources"] = dict(minh=own, ban=extra)
                if extra:
                    out["sources"]["banMeta"] = {r[0]: r[1] for r in con.execute("SELECT key,value FROM ban.nguon")}
                    out["sources"]["used"] = {r[0]: r[1] for r in con.execute("SELECT nguon,COUNT(*) FROM minutes GROUP BY 1")}
                if own and extra:
                    out["crossCheck"] = cross_check(con)
        return out


# ------------------------------------------------------------------ phân tích
def cross_check(con):
    """Đối chiếu ảnh cuối phút của hai nguồn ở các phút cùng có (giờ khớp liên tục)."""
    rows = con.execute("""SELECT a.day,a.symbol,a.minute,fa.bids,fa.asks,fa.source_time,fb.bids,fb.asks,fb.source_time
        FROM minh.minutes a JOIN ban.minutes b ON a.day=b.day AND a.symbol=b.symbol AND a.minute=b.minute
        JOIN minh.frames fa ON fa.id=a.id JOIN ban.frames fb ON fb.id=b.id""").fetchall()
    n = best = top3p = top3 = same_t = 0
    by_day = {}
    for d, sym, m, ab, aa, at, bb, ba, bt in rows:
        if not continuous(m):
            continue
        ab, aa, bb, ba = map(json.loads, (ab, aa, bb, ba))
        n += 1
        ok_best = bool(ab and bb and aa and ba and ab[0][0] == bb[0][0] and aa[0][0] == ba[0][0])
        best += ok_best
        top3p += [x[0] for x in ab] == [x[0] for x in bb] and [x[0] for x in aa] == [x[0] for x in ba]
        top3 += ab == bb and aa == ba
        same_t += at == bt
        dd = by_day.setdefault(d, [0, 0])
        dd[0] += 1
        dd[1] += ok_best
    pct = lambda x: x / n * 100 if n else None
    return dict(n=n, bestPct=pct(best), top3PricePct=pct(top3p), top3AllPct=pct(top3), sameTimePct=pct(same_t),
                byDay={d: dict(n=v[0], bestPct=v[1] / v[0] * 100) for d, v in sorted(by_day.items())})


def book_stats(series):
    cont = [r for r in series if continuous(r["m"])]
    sp = [r["spread"] for r in cont if r["spread"] is not None]
    im = [r["imb"] for r in cont if r["imb"] is not None]
    tk = [r["ticks"] for r in cont if r["ticks"] is not None]
    return dict(bookMinutes=len(series), bookFirst=series[0]["m"] if series else None,
                bookCont=len(cont), spreadMedian=statistics.median(sp) if sp else None,
                imbMedian=statistics.median(im) if im else None,
                oneTickShare=sum(1 for t in tk if abs(t - 1) < 1e-9) / len(tk) if tk else None,
                bidHeavyShare=sum(1 for x in im if x > 0) / len(im) if im else None)


def slot_coverage(bars, book, runs):
    """Trạng thái từng phút trên trục phiên.

    bar:  1 = có nến, 0 = không có nến.
    book: 'ok' có ảnh sổ lệnh · 'off' bộ thu chưa chạy/đã tắt · 'gap' bộ thu chạy nhưng không có bản tin hợp lệ.
    """
    bar_set = {b[0] for b in bars}
    book_src = {r["m"]: r.get("nguon", "minh") for r in book}
    book_set = set(book_src)
    spans = []
    for r in runs:
        try:
            a = datetime.fromisoformat(r["opened"])
            b = datetime.fromisoformat(r["closed"] or r["seen"])
            spans.append((a.strftime("%H:%M"), b.strftime("%H:%M")))
        except (TypeError, ValueError):
            pass
    out = []
    for m in SLOTS:
        if m in book_set:
            st = "ok"
        elif any(a <= m <= b for a, b in spans) and m != "14:45":
            st = "gap"
        else:
            st = "off"
        out.append([m, 1 if m in bar_set else 0, st, book_src.get(m)])
    return out


def highlights(board):
    """Những điểm đáng chú ý giữa ba mã — chỉ so sánh số đã có, không suy diễn nguyên nhân."""
    rows = [r for r in board if r.get("close") is not None]
    out = []
    tc = [r for r in rows if r.get("chgRef") is not None]
    ref = [r for r in rows if r.get("chgPrev") is not None]
    if tc:
        big = max(tc, key=lambda r: abs(r["chgRef"]))
        out.append(dict(symbol=big["symbol"], kind="move",
                        text=f"{big['symbol']} biến động mạnh nhất: {vn_pct(big['chgRef'])} so với giá tham chiếu {vn_num(big['ref'])} đ."))
    elif ref:
        big = max(ref, key=lambda r: abs(r["chgPrev"]))
        out.append(dict(symbol=big["symbol"], kind="move",
                        text=f"{big['symbol']} biến động mạnh nhất: {vn_pct(big['chgPrev'])} so với đóng cửa phiên {dlabel(big['prevDay'])}."))
    elif rows:
        big = max(rows, key=lambda r: abs(r["chgOpen"]))
        out.append(dict(symbol=big["symbol"], kind="move",
                        text=f"{big['symbol']} biến động mạnh nhất: {vn_pct(big['chgOpen'])} so với giá mở {big['openMinute']}."))
    vr = [r for r in rows if r.get("volRatio")]
    if vr:
        top = max(vr, key=lambda r: r["volRatio"])
        out.append(dict(symbol=top["symbol"], kind="volume",
                        text=f"{top['symbol']} có khối lượng bằng {vn_num(top['volRatio'], 2)} lần trung bình {top['volAvgDays']} phiên trước."))
    sp = [r for r in board if r.get("spreadMedian") is not None]
    if len(sp) >= 2:
        wide = max(sp, key=lambda r: r["spreadMedian"])
        out.append(dict(symbol=wide["symbol"], kind="spread",
                        text=f"{wide['symbol']} có chênh lệch mua–bán trung vị cao nhất: {vn_num(wide['spreadMedian'], 1)} bps (các phút khớp lệnh liên tục có sổ)."))
    return out


def _ranges(minutes):
    """['09:15','09:16','09:17','10:02'] → '09:15–09:17, 10:02'."""
    out, start, prev = [], None, None
    for m in minutes:
        if prev is not None and mnum(m) == mnum(prev) + 1:
            prev = m
            continue
        if start:
            out.append(start if start == prev else f"{start}–{prev}")
        start = prev = m
    if start:
        out.append(start if start == prev else f"{start}–{prev}")
    return ", ".join(out[:4]) + (" …" if len(out) > 4 else "")


def summarize(symbol, day, q, bars, book, runs, coverage, first_frame=None, flow=None):
    """Kết luận phiên bằng câu tiếng Việt, mỗi câu kèm cơ sở tính để đối chiếu."""
    out = []
    if not bars and not book:
        return [dict(key="none", title="Chưa có dữ liệu", text=f"Chưa có nến hoặc sổ lệnh của {symbol} ngày {dlabel(day)}.", basis="")]
    # 1. Giá
    if bars:
        verb = lambda x: "tăng" if x > 0 else "giảm" if x < 0 else "đi ngang"
        close_txt = f"{symbol} {'đóng cửa' if q['final'] else 'có giá gần nhất'} {vn_num(q['close'])} đ (nến {q['closeMinute']})"
        parts = []
        if q.get("ref"):
            parts.append(f"{verb(q['chgRef'])} {vn_pct(abs(q['chgRef']), sign=False)} so với giá tham chiếu {vn_num(q['ref'])} đ"
                         if q["chgRef"] else f"bằng giá tham chiếu {vn_num(q['ref'])} đ")
        elif q.get("prevClose"):
            parts.append(f"{verb(q['chgPrev'])} {vn_pct(abs(q['chgPrev']), sign=False)} so với giá đóng cửa phiên {dlabel(q['prevDay'])} ({vn_num(q['prevClose'])} đ)"
                         if q["chgPrev"] else f"bằng giá đóng cửa phiên {dlabel(q['prevDay'])}")
        parts.append(f"{verb(q['chgOpen'])} {vn_pct(abs(q['chgOpen']), sign=False)} so với giá mở {vn_num(q['open'])} đ của nến đầu {q['openMinute']}"
                     if q["chgOpen"] else f"bằng giá mở của nến đầu {q['openMinute']}")
        out.append(dict(key="price", title="Giá", text=close_txt + ", " + "; ".join(parts) + ".",
                        basis=("Giá đóng của nến cuối so với giá tham chiếu chính thức của ngày (masterdata SSI, dữ liệu bổ sung) và giá mở nến đầu trong ngày."
                               if q.get("ref") else "Giá đóng của nến cuối so với giá đóng nến 14:45 phiên trước và giá mở nến đầu trong ngày.")
                              + " Nến 1 phút từ CSV SSI, đã khử trùng theo phút."))
        rng = (q["high"] - q["low"]) / q["low"] * 100
        out.append(dict(key="range", title="Biên độ",
                        text=f"Giá cao nhất {vn_num(q['high'])} đ lúc {q['highMinute']}, thấp nhất {vn_num(q['low'])} đ lúc {q['lowMinute']}; khoảng dao động {vn_pct(rng, sign=False)} so với giá thấp nhất.",
                        basis="Max của giá cao và min của giá thấp trên các nến 1 phút trong ngày."))
        # 2. Khối lượng
        vol = q["volume"]
        ato = next((b[5] for b in bars if b[0] == "09:15"), None)
        atc = next((b[5] for b in bars if b[0] == "14:45"), None)
        am = sum(b[5] for b in bars if "09:16" <= b[0] <= "11:29")
        pm = sum(b[5] for b in bars if "13:00" <= b[0] <= "14:29")
        cont = [b for b in bars if "09:16" <= b[0] <= "14:29"]
        peak = max(cont, key=lambda b: b[5]) if cont else None
        txt = f"Tổng khối lượng các nến là {vn_num(vol)} cổ phiếu"
        if q.get("volRatio"):
            txt += f", bằng {vn_num(q['volRatio'], 2)} lần trung bình {q['volAvgDays']} phiên đầy đủ trước đó ({vn_num(q['volAvg'])} cp)"
        if q.get("vol20Ratio"):
            txt += f"; bằng {vn_num(q['vol20Ratio'], 2)} lần trung bình 20 phiên theo giá ngày ({vn_num(q['vol20'])} cp)"
        txt += "."
        seg = []
        if ato is not None:
            seg.append(f"nến 09:15 (gồm khớp mở cửa) {vn_pct(ato / vol * 100, 1, False)}")
        seg.append(f"khớp liên tục buổi sáng {vn_pct(am / vol * 100, 1, False)}")
        seg.append(f"buổi chiều {vn_pct(pm / vol * 100, 1, False)}")
        if atc is not None:
            seg.append(f"nến 14:45 (khớp đóng cửa) {vn_pct(atc / vol * 100, 1, False)}")
        txt += " Tỷ trọng: " + ", ".join(seg) + "."
        if peak:
            txt += f" Phút khớp liên tục có khối lượng lớn nhất là {peak[0]} với {vn_num(peak[5])} cp."
        out.append(dict(key="volume", title="Khối lượng", text=txt,
                        basis="Cộng cột volume của các nến 1 phút sau khi khử trùng. Sáng: 09:16–11:29, chiều: 13:00–14:29."))
    else:
        out.append(dict(key="price", title="Giá", text=f"Chưa có nến giá của {symbol} ngày {dlabel(day)}, nên chưa kết luận về biến động giá.", basis=""))
    # 3. Sổ lệnh
    cont = [r for r in book if continuous(r["m"])]
    if cont:
        st = book_stats(book)
        sp = [r["spread"] for r in cont if r["spread"] is not None]
        lo, hi = min(sp), max(sp)
        out.append(dict(key="spread", title="Chênh lệch mua–bán",
                        text=f"Trong {len(cont)} phút khớp lệnh liên tục có sổ lệnh, chênh lệch giá mua–bán tốt nhất có trung vị {vn_num(st['spreadMedian'], 1)} bps"
                             f" (dao động {vn_num(lo, 1)}–{vn_num(hi, 1)} bps); {vn_pct(st['oneTickShare'] * 100, 0, False)} số phút chỉ cách một bước giá.",
                        basis="Ảnh sổ lệnh cuối mỗi phút (bản tin hợp lệ cuối cùng theo giờ máy nhận). Spread = (giá bán tốt nhất − giá mua tốt nhất) / giá giữa × 10.000. Không gồm 09:00–09:14 (ATO) và 14:30–14:44 (ATC)."))
        im = [r["imb"] for r in cont if r["imb"] is not None]
        if im:
            last = cont[-1]
            side = lambda x: "phía mua" if x > 0 else "phía bán" if x < 0 else "hai phía bằng nhau"
            out.append(dict(key="imbalance", title="Lượng chờ ba mức",
                            text=f"Ở {vn_pct(st['bidHeavyShare'] * 100, 0, False)} số phút, khối lượng chờ mua ba mức đầu lớn hơn chờ bán (trung vị mất cân bằng {vn_num(st['imbMedian'] * 100, 1)}%)."
                                 f" Ảnh chụp cuối giờ khớp liên tục lúc {last['t'][:8]}: chờ mua {vn_num(last['bq'])} cp, chờ bán {vn_num(last['aq'])} cp, nghiêng về {side(last['imb'] or 0)}.",
                            basis="Mất cân bằng = (KL chờ mua − KL chờ bán) / tổng, trên ba mức giá tốt nhất mỗi phía. Một ảnh chụp chỉ mô tả đúng thời điểm đó; lệnh chờ có thể bị hủy hoặc sửa ngay sau."))
    # 3b. Bên chủ động (từ từng lần khớp, nếu có)
    fl = [r for r in (flow or []) if continuous(r[0])]
    if fl:
        buy, sell, unk = sum(r[2] for r in fl), sum(r[3] for r in fl), sum(r[4] for r in fl)
        tot = buy + sell + unk
        if tot:
            cv = sum(b[5] for b in bars if continuous(b[0]))
            txt = (f"Trong giờ khớp liên tục có {vn_num(tot)} cp khớp: mua chủ động {vn_pct(buy / tot * 100, 1, False)},"
                   f" bán chủ động {vn_pct(sell / tot * 100, 1, False)}, không rõ bên {vn_pct(unk / tot * 100, 1, False)}.")
            if cv:
                txt += f" Tổng này lệch {vn_pct((tot - cv) / cv * 100, 2)} so với tổng khối lượng nến cùng khung giờ."
            out.append(dict(key="flow", title="Bên chủ động", text=txt,
                            basis="Cộng từng lần khớp (trade.csv của dữ liệu bổ sung) theo cờ bên chủ động B/S mà SSI gửi kèm; khớp ATO/ATC thường không rõ bên. Đây là mô tả khối lượng đã khớp, không phải dự báo hướng giá."))
    # 4. Độ phủ
    slots_cont = [c for c in coverage if continuous(c[0])]
    ok = sum(1 for c in slots_cont if c[2] == "ok")
    off = [c[0] for c in slots_cont if c[2] == "off"]
    gap = [c[0] for c in slots_cont if c[2] == "gap"]
    if not book:
        cov = f"Không có sổ lệnh ngày {dlabel(day)}: bộ thu realtime không chạy, nên phần thanh khoản chỉ dựa trên nến giá."
    else:
        cov = f"Sổ lệnh phủ {ok}/{len(slots_cont)} phút khớp lệnh liên tục."
        if first_frame:
            cov += f" Bản tin sổ lệnh đầu tiên của {symbol} được ghi lúc {first_frame}."
        if off:
            cov += f" {len(off)} phút không có sổ vì bộ thu chưa chạy hoặc đã tắt ({_ranges(off)})."
        if gap:
            cov += f" {len(gap)} phút bộ thu đã mở nhưng chưa ghi được bản tin hợp lệ ({_ranges(gap)})."
    out.append(dict(key="coverage", title="Độ phủ dữ liệu", text=cov,
                    basis="So trục phút 09:15–11:29 và 13:00–14:29 với bảng minutes và bảng runs trong SQLite."))
    return out
