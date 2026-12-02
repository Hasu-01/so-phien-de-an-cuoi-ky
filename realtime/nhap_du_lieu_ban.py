"""Nhập dữ liệu HOSE do bạn ghi (thư mục data/ hoặc data.zip) thành nguồn bổ sung cho Sổ Phiên.

    py -3 .\\realtime\\nhap_du_lieu_ban.py D:\\duong-dan\\data.zip
    py -3 .\\realtime\\nhap_du_lieu_ban.py D:\\duong-dan\\data   (thư mục đã giải nén)

Kết quả: realtime/data/so_phien_ban.sqlite3 (KHÔNG sửa so_phien.sqlite3 của bộ thu).
Web tự đọc thêm file này: phút nào bộ thu của mình đã có thì giữ dữ liệu của mình, phút nào thiếu
mới dùng dữ liệu bổ sung, và mọi ảnh sổ lệnh đều ghi rõ nguồn.

Xử lý giống hệt bộ thu realtime/so_phien.py:
  - chỉ nhận bản tin trong giờ phiên 09:00–11:30 và 13:00–14:45 (theo giờ máy nhận);
  - kiểm tra thứ tự mức giá, giá/KL hợp lệ bằng chính hàm side() của bộ thu;
  - loại bản tin đến muộn (giờ SSI lùi) và bản tin lặp liên tiếp cùng giờ và cùng sổ;
  - spread, độ sâu, mất cân bằng tính trên 3 mức đầu (dữ liệu bạn có 10 mức; bản gốc 10 mức giữ trong cột raw);
  - ảnh cuối phút = bản tin hợp lệ cuối cùng máy nhận trong phút đó.
Ngoài ra nhập: giá tham chiếu/trần/sàn (masterdata.csv), khớp lệnh gộp theo phút (trade.csv)
và giá theo ngày (gia_ngay.csv, nếu có) của các mã theo dõi + VNINDEX để làm bối cảnh dài hạn.
"""
import argparse
import csv
import io
import json
import sqlite3
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from so_phien import VN, session_at, side, stamp  # noqa: E402  (dùng lại đúng logic bộ thu)

SYMBOLS = ("SSI", "HPG", "FPT")
ID_OFFSET = 1_000_000_000   # tránh trùng id với so_phien.sqlite3
SOURCE = "Dữ liệu bổ sung (bộ ghi HOSE của bạn)"


class Source:
    """Đọc thống nhất từ data.zip hoặc thư mục data/."""

    def __init__(self, path: Path):
        self.path = path
        if path.is_file() and zipfile.is_zipfile(path):
            self.zip = zipfile.ZipFile(path)
            names = [n for n in self.zip.namelist() if not n.endswith("/")]
            # bỏ qua tên đáng ngờ (đường dẫn tuyệt đối, ..)
            self.names = [n for n in names if not n.startswith("/") and ".." not in Path(n).parts]
        else:
            self.zip = None
            self.names = [p.relative_to(path).as_posix() for p in path.rglob("*") if p.is_file()]

    def open(self, name):
        if self.zip:
            return io.TextIOWrapper(self.zip.open(name), encoding="utf-8-sig", newline="")
        return (self.path / name).open(encoding="utf-8-sig", newline="")

    def find(self, filename):
        return next((n for n in self.names if n.split("/")[-1] == filename), None)

    def days(self):
        out = {}
        for n in self.names:
            parts = n.split("/")
            if len(parts) >= 2 and len(parts[-2]) == 10 and parts[-2][4] == "-":
                out.setdefault(parts[-2], {})[parts[-1]] = n
        return dict(sorted(out.items()))


def schema(db):
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE events(id INTEGER PRIMARY KEY,day TEXT,at TEXT,part TEXT,note TEXT);
        CREATE INDEX events_day ON events(day,id);
        CREATE TABLE runs(id INTEGER PRIMARY KEY,day TEXT,part TEXT,opened TEXT,seen TEXT,closed TEXT,reason TEXT);
        CREATE TABLE frames(id INTEGER PRIMARY KEY,run INTEGER,day TEXT,part TEXT,symbol TEXT,
            source_time TEXT,event_time TEXT,received_at TEXT,raw TEXT,bids TEXT,asks TEXT,
            spread REAL,depth INTEGER,imbalance REAL,quality TEXT,usable INTEGER);
        CREATE INDEX frame_day ON frames(day,symbol,id);
        CREATE TABLE minutes(day TEXT,symbol TEXT,minute TEXT,id INTEGER,PRIMARY KEY(day,symbol,minute));
        CREATE TABLE tham_chieu(day TEXT,symbol TEXT,ref REAL,ceiling REAL,floor REAL,PRIMARY KEY(day,symbol));
        CREATE TABLE khop_phut(day TEXT,symbol TEXT,minute TEXT,n INTEGER,vol INTEGER,buy INTEGER,sell INTEGER,
            unk INTEGER,first REAL,last REAL,high REAL,low REAL,value REAL,PRIMARY KEY(day,symbol,minute));
        CREATE TABLE gia_ngay(date TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume INTEGER,value REAL,
            PRIMARY KEY(date,symbol));
        CREATE TABLE nguon(key TEXT PRIMARY KEY,value TEXT);
    """)


def analyze(row, n_levels=10):
    bp = [row.get(f"bid{i}_price", "") for i in range(1, n_levels + 1)]
    bv = [row.get(f"bid{i}_vol", "") for i in range(1, n_levels + 1)]
    ap = [row.get(f"ask{i}_price", "") for i in range(1, n_levels + 1)]
    av = [row.get(f"ask{i}_vol", "") for i in range(1, n_levels + 1)]
    raw = json.dumps([bp, bv, ap, av], separators=(",", ":"))
    bid = side(bp, bv, True)
    ask = side(ap, av, False)
    if not bid and not ask:
        raise ValueError("sổ lệnh rỗng")
    bid3, ask3 = bid[:3], ask[:3]
    spread = depth = imbalance = None
    flags = []
    if bid3 and ask3 and ask3[0][0] >= bid3[0][0]:
        b, a = bid3[0][0], ask3[0][0]
        spread = (a - b) * 20000 / (a + b)
    else:
        flags.append("thiếu giá hai phía hoặc giá chéo")
    if min(len(bid3), len(ask3)) >= 3:
        buy, sell = sum(q for _, q in bid3), sum(q for _, q in ask3)
        depth = buy + sell
        imbalance = (buy - sell) / depth if depth else None
    else:
        flags.append("thiếu 3 mức mỗi phía")
    return raw, bid3, ask3, spread, depth, imbalance, flags


def parse_ssi_time(value, received):
    try:
        t = datetime.strptime(value.strip()[:19], "%Y/%m/%d %H:%M:%S")
        return t.replace(tzinfo=VN)
    except ValueError:
        return None


def import_day(db, src, day, files, symbols, ids, stats):
    quotes = sorted(n for k, n in files.items() if k.startswith("quote_") and k.endswith(".csv"))
    if not quotes:
        return
    runs = {}
    last = {}
    for name in quotes:
        with src.open(name) as f:
            reader = csv.reader(f)
            header = next(reader)
            si = header.index("symbol")
            for vals in reader:
                if len(vals) <= si or vals[si].upper() not in symbols:
                    continue
                row = dict(zip(header, vals))
                sym = vals[si].upper()
                try:
                    received = datetime.fromisoformat(row["recv_time"])
                except (KeyError, ValueError):
                    stats["bad_time"] += 1
                    continue
                sess = session_at(received, ())
                if not sess or sess[0] != day:
                    stats["outside"] += 1
                    continue
                part = sess[1]
                key = (day, part)
                if key not in runs:
                    rid = ids["run"] = ids["run"] + 1
                    runs[key] = dict(id=rid, opened=received, seen=received, n=0)
                    db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", (rid, day, part, stamp(received), None, None, None))
                r = runs[key]
                r["seen"] = max(r["seen"], received)
                r["n"] += 1
                flags, usable = [], True
                try:
                    raw, bid, ask, spread, depth, imb, flags = analyze(row)
                except (ValueError, TypeError, OverflowError):
                    raw = json.dumps([row.get(k, "") for k in row], separators=(",", ":"))
                    bid, ask, spread, depth, imb = [], [], None, None, None
                    flags = ["mức giá hoặc khối lượng không hợp lệ"]
                    usable = False
                source = row.get("time", "")
                parsed = parse_ssi_time(source, received)
                event = stamp(parsed) if parsed else None
                if not parsed:
                    flags.append("thiếu giờ SSI hợp lệ")
                elif session_at(parsed, ()) != (day, part):
                    flags.append("giờ SSI ngoài phiên nhận")
                    usable = False
                high, prev = last.get(sym, ("", ""))
                if usable and event and event < high:
                    flags.append("đến muộn")
                    usable = False
                elif usable and event and (event, raw) == (high, prev):
                    flags.append("lặp liên tiếp cùng giờ và sổ")
                    usable = False
                fid = ids["frame"] = ids["frame"] + 1
                db.execute("INSERT INTO frames VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (fid, r["id"], day, part, sym, source, event, stamp(received), raw, json.dumps(bid),
                            json.dumps(ask), spread, depth, imb, " · ".join(flags), int(usable)))
                stats["frames"] += 1
                if usable:
                    stats["usable"] += 1
                    db.execute("INSERT OR REPLACE INTO minutes VALUES(?,?,?,?)", (day, sym, received.strftime("%H:%M"), fid))
                    if event:
                        last[sym] = (event, raw)
    for (d, part), r in runs.items():
        db.execute("UPDATE runs SET seen=?,closed=?,reason=? WHERE id=?",
                   (stamp(r["seen"]), stamp(r["seen"]), f"{SOURCE} · {r['n']} bản tin", r["id"]))
        db.execute("INSERT INTO events(day,at,part,note) VALUES(?,?,?,?)",
                   (d, stamp(r["opened"]), part, f"Nhập {SOURCE.lower()}: bắt đầu phiên {part.lower()}"))
        db.execute("INSERT INTO events(day,at,part,note) VALUES(?,?,?,?)",
                   (d, stamp(r["seen"]), part, f"Nhập {SOURCE.lower()}: hết phiên {part.lower()} · {r['n']} bản tin"))

    # Giá tham chiếu
    if "masterdata.csv" in files:
        with src.open(files["masterdata.csv"]) as f:
            for row in csv.DictReader(f):
                if row.get("board") == "HOSE" and row.get("symbol") in symbols:
                    db.execute("INSERT OR REPLACE INTO tham_chieu VALUES(?,?,?,?,?)",
                               (day, row["symbol"], float(row["refPrice"]), float(row["ceiling"]), float(row["floor"])))
                    stats["ref"] += 1
    # Khớp lệnh theo phút (giờ SSI của lệnh khớp)
    if "trade.csv" in files:
        agg = {}
        with src.open(files["trade.csv"]) as f:
            reader = csv.reader(f)
            header = next(reader)
            si = header.index("symbol")
            for vals in reader:
                if len(vals) <= si or vals[si] not in symbols:
                    continue
                row = dict(zip(header, vals))
                sym = vals[si]
                try:
                    p, v = float(row["price"]), int(float(row["volume"]))
                    t = row["time"].strip()
                    minute = t[11:16]
                except (KeyError, ValueError):
                    stats["bad_trade"] += 1
                    continue
                if not t.startswith(day.replace("-", "/")) or p <= 0 or v <= 0:
                    stats["bad_trade"] += 1
                    continue
                a = agg.setdefault((sym, minute), dict(n=0, vol=0, buy=0, sell=0, unk=0, first=p, last=p, high=p, low=p, value=0.0))
                a["n"] += 1
                a["vol"] += v
                a["value"] += p * v
                s = (row.get("side") or "").strip().upper()
                a["buy" if s == "B" else "sell" if s == "S" else "unk"] += v
                a["last"], a["high"], a["low"] = p, max(a["high"], p), min(a["low"], p)
                stats["trades"] += 1
        for (sym, minute), a in agg.items():
            db.execute("INSERT INTO khop_phut VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (day, sym, minute, a["n"], a["vol"], a["buy"], a["sell"], a["unk"], a["first"], a["last"], a["high"], a["low"], a["value"]))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("nguon", type=Path, help="data.zip hoặc thư mục data/ của bạn")
    p.add_argument("--out", type=Path, default=ROOT / "data" / "so_phien_ban.sqlite3")
    p.add_argument("--ma", default=",".join(SYMBOLS), help="Danh sách mã, mặc định SSI,HPG,FPT")
    a = p.parse_args()
    if not a.nguon.exists():
        sys.exit(f"Không thấy {a.nguon}")
    symbols = tuple(s.strip().upper() for s in a.ma.split(",") if s.strip())
    src = Source(a.nguon)
    days = src.days()
    if not days:
        sys.exit("Không thấy thư mục ngày dạng YYYY-MM-DD trong nguồn.")
    tmp = a.out.with_suffix(".dang-tao")
    for f in (tmp, Path(str(tmp) + "-wal"), Path(str(tmp) + "-shm")):
        f.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    schema(db)
    ids = dict(run=ID_OFFSET, frame=ID_OFFSET)
    stats = dict(frames=0, usable=0, outside=0, bad_time=0, ref=0, trades=0, bad_trade=0, daily=0, bad_daily=0)
    for day, files in days.items():
        before = stats["frames"]
        with db:
            import_day(db, src, day, files, symbols, ids, stats)
        print(f"{day}: {stats['frames'] - before} bản tin sổ lệnh", flush=True)
    daily = src.find("gia_ngay.csv")
    if daily:
        with src.open(daily) as f, db:
            for row in csv.DictReader(f):
                if row.get("symbol") not in symbols + ("VNINDEX",):
                    continue
                try:
                    vals = [float(row[k]) for k in ("open", "high", "low", "close")]
                    db.execute("INSERT OR REPLACE INTO gia_ngay VALUES(?,?,?,?,?,?,?,?)",
                               (row["date"], row["symbol"], *vals, int(float(row["volume"] or 0)), float(row["value"] or 0)))
                    stats["daily"] += 1
                except (KeyError, ValueError):
                    stats["bad_daily"] += 1
        print(f"gia_ngay.csv: {stats['daily']} dòng giá ngày", flush=True)
    with db:
        db.executemany("INSERT INTO nguon VALUES(?,?)", [
            ("mo_ta", SOURCE), ("tep", a.nguon.name), ("ma", ",".join(symbols)),
            ("nhap_luc", stamp(datetime.now(VN))), ("thong_ke", json.dumps(stats))])
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.execute("PRAGMA journal_mode=DELETE")
    db.execute("VACUUM")
    db.close()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp.replace(a.out)
    print(f"Xong → {a.out}")
    print(f"  {stats['frames']} bản tin ({stats['usable']} hợp lệ), {stats['outside']} ngoài giờ phiên bị bỏ,"
          f" {stats['trades']} lần khớp, {stats['ref']} giá tham chiếu.")


if __name__ == "__main__":
    main()
