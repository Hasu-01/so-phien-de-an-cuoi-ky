"""Kiểm thử lớp dữ liệu web Sổ Phiên.

Chạy từ thư mục dự án:  py -3 -m unittest discover -s so-phien-web -p "test_*.py" -v
Phần A dùng dữ liệu tự tạo (không cần dữ liệu thật). Phần B đối chiếu với
dữ liệu thật trong realtime/data và tự bỏ qua nếu chưa có.
"""
import csv
import json
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import du_lieu as D  # noqa: E402

REAL = HERE.parent / "realtime"
HAS_REAL = (REAL / "data" / "so_phien.sqlite3").is_file() and any((REAL / "data" / "lich_su_1m").glob("*.csv"))
HAS_EXTRA = HAS_REAL and (REAL / "data" / "so_phien_ban.sqlite3").is_file()


def own_only():
    """Model chỉ đọc bộ thu của mình (bỏ qua dữ liệu bổ sung) để kiểm thử dữ liệu gốc."""
    m = D.Model(REAL)
    m.extra = REAL / "data" / "__khong_co__.sqlite3"
    return m


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "tradingDate", "open", "high", "low", "close", "volume"])
        w.writerows(rows)


def make_db(path):
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE events(id INTEGER PRIMARY KEY,day TEXT,at TEXT,part TEXT,note TEXT);
        CREATE TABLE runs(id INTEGER PRIMARY KEY,day TEXT,part TEXT,opened TEXT,seen TEXT,closed TEXT,reason TEXT);
        CREATE TABLE frames(id INTEGER PRIMARY KEY,run INTEGER,day TEXT,part TEXT,symbol TEXT,source_time TEXT,
            event_time TEXT,received_at TEXT,raw TEXT,bids TEXT,asks TEXT,spread REAL,depth INTEGER,imbalance REAL,
            quality TEXT,usable INTEGER);
        CREATE TABLE minutes(day TEXT,symbol TEXT,minute TEXT,id INTEGER,PRIMARY KEY(day,symbol,minute));""")
    return con


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "lich_su_1m").mkdir(parents=True)
        self.folder = self.tmp / "data" / "lich_su_1m"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_dedupe_khong_cong_trung_khoi_luong(self):
        a = [["SSI", "2026/11/26 09:15:00", 100, 110, 90, 105, 1000],
             ["SSI", "2026/11/26 09:15:00", 100, 110, 90, 105, 1000],   # trùng y hệt trong cùng file
             ["SSI", "2026/11/26 09:16:00", 105, 106, 104, 105, 500]]
        b = [["SSI", "2026/11/26 09:16:00", 105, 106, 104, 106, 500],   # lần tải sau sửa giá đóng
             ["SSI", "2026/11/26 09:17:00", 106, 107, 105, 107, 300]]
        write_csv(self.folder / "SSI_20261120_20261126_1451.csv", a)
        write_csv(self.folder / "SSI_20261121_20261127_2311.csv", b)
        cs = D.CandleStore(self.folder).load("SSI")
        bars = cs["by_day"]["2026-11-26"]
        self.assertEqual([b[0] for b in bars], ["09:15", "09:16", "09:17"])
        self.assertEqual(sum(b[5] for b in bars), 1800)          # không phải 2800 hay 2300
        self.assertEqual(bars[1][4], 106)                         # giữ bản của lần tải sau
        self.assertEqual(cs["exact"], 1)
        self.assertEqual(len(cs["conflicts"]), 1)
        self.assertEqual(cs["conflicts"][0]["keptFile"], "SSI_20261121_20261127_2311.csv")

    def test_thu_tu_file_theo_lan_tai(self):
        # Tên file sắp theo thứ tự chữ có thể khác thứ tự thời gian tải; quy tắc dùng ngày-giờ trong tên.
        write_csv(self.folder / "SSI_20261119_20261125_1447.csv", [["SSI", "2026/11/25 10:00:00", 1, 1, 1, 1, 7]])
        write_csv(self.folder / "SSI_20261119_20261125_1230.csv", [["SSI", "2026/11/25 10:00:00", 1, 1, 1, 1, 5]])
        cs = D.CandleStore(self.folder).load("SSI")
        self.assertEqual(cs["by_day"]["2026-11-25"][0][5], 7)

    def test_dong_hong_bi_bo_qua(self):
        write_csv(self.folder / "SSI_x.csv", [["SSI", "2026/11/26 09:15:00", 100, 90, 95, 100, 10],  # high < low
                                              ["SSI", "", 1, 1, 1, 1, 1],
                                              ["SSI", "2026/11/26 09:16:00", 100, 101, 99, 100, 10]])
        rows, skipped = D.read_csv(self.folder / "SSI_x.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(skipped, 2)

    def test_buoc_gia_va_dinh_dang(self):
        self.assertEqual(D.tick_size(9990), 10)
        self.assertEqual(D.tick_size(19000), 50)
        self.assertEqual(D.tick_size(50000), 100)
        self.assertEqual(D.vn_num(27800700), "27.800.700")
        self.assertEqual(D.vn_num(26.28, 1), "26,3")
        self.assertEqual(D.vn_pct(-2.0725), "−2,07%")
        self.assertEqual(D.vn_pct(0.001), "+<0,01%")

    def test_mau_tinh_tay_readme(self):
        # README bộ thu: bid 24.950, ask 25.050, B=12.000, A=8.000 → 40 bps, độ sâu 20.000, mất cân bằng +0,20.
        b, a = 24950, 25050
        self.assertAlmostEqual((a - b) * 20000 / (a + b), 40.0)
        self.assertAlmostEqual((12000 - 8000) / 20000, 0.20)

    def _db_day(self):
        db = self.tmp / "data" / "so_phien.sqlite3"
        con = make_db(db)
        con.execute("INSERT INTO runs VALUES(1,'2026-11-25','Sáng','2026-11-25T10:01:16+07:00','2026-11-25T11:30:00+07:00','2026-11-25T11:30:01+07:00','Đã chốt phiên')")
        bids, asks = [[19000, 300], [18950, 200], [18900, 100]], [[19050, 100], [19100, 100], [19150, 100]]
        for i, m in enumerate(["10:01", "10:02", "10:04"], 1):
            con.execute("INSERT INTO frames VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (i, 1, "2026-11-25", "Sáng", "SSI", f"2026/11/25 {m}:59", None, f"2026-11-25T{m}:59.5+07:00",
                         "[]", json.dumps(bids), json.dumps(asks), 26.28, 900, 300 / 900, "", 1))
            con.execute("INSERT INTO minutes VALUES('2026-11-25','SSI',?,?)", (m, i))
        con.commit()
        con.close()
        write_csv(self.folder / "SSI_a.csv", [["SSI", f"2026/11/25 {m}:00", 19000, 19050, 19000, 19050, 100]
                                              for m in ("09:15", "09:16", "10:01", "10:02", "10:03", "10:04")])

    def test_phut_thieu_so_lenh_duoc_phan_loai(self):
        self._db_day()
        s = D.Model(self.tmp).session("SSI", "2026-11-25")
        cov = {c[0]: c[2] for c in s["coverage"]}
        self.assertEqual(cov["09:30"], "off")       # trước khi bộ thu chạy
        self.assertEqual(cov["10:01"], "ok")
        self.assertEqual(cov["10:03"], "gap")       # bộ thu chạy nhưng không có ảnh
        self.assertEqual(cov["12:00"] if "12:00" in cov else "nghỉ trưa", "nghỉ trưa")
        self.assertEqual(s["firstFrame"], "10:01:59")
        self.assertEqual(s["book"][0]["ticks"], 1.0)
        self.assertEqual(s["book"][0]["bq"], 600)
        text = " ".join(x["text"] for x in s["summary"])
        self.assertIn("10:01:59", text)
        self.assertIn("so với giá mở", text)        # có ghi mốc so sánh

    def test_khong_co_sqlite_van_mo_duoc(self):
        write_csv(self.folder / "SSI_a.csv", [["SSI", "2026/11/27 09:15:00", 1, 1, 1, 1, 1]])
        m = D.Model(self.tmp)
        ov = m.overview("")
        self.assertEqual(ov["day"], "2026-11-27")
        s = m.session("SSI", "2026-11-27")
        self.assertEqual(s["book"], [])
        self.assertTrue(any("không có sổ lệnh" in x["text"].lower() for x in s["summary"]))

    def test_ngay_moi_tu_duoc_nhan(self):
        write_csv(self.folder / "SSI_a.csv", [["SSI", "2026/11/27 09:15:00", 1, 1, 1, 1, 1]])
        m = D.Model(self.tmp)
        self.assertEqual(m.overview("")["day"], "2026-11-27")
        write_csv(self.folder / "SSI_20261124_20261130_1500.csv", [["SSI", "2026/11/30 09:15:00", 1, 1, 1, 1, 1]])
        self.assertEqual(m.overview("")["day"], "2026-11-30")


def indicators_reference(closes):
    """Cách tính độc lập (Python thuần) để đối chiếu indicators.js."""
    n = len(closes)
    sma = [statistics.fmean(closes[i - 19:i + 1]) if i >= 19 else None for i in range(n)]
    sd = [statistics.pstdev(closes[i - 19:i + 1]) if i >= 19 else None for i in range(n)]

    def ema(vals, p):
        out, prev, seen = [], None, []
        for v in vals:
            if v is None:
                out.append(None)
                continue
            if prev is None:
                seen.append(v)
                if len(seen) == p:
                    prev = sum(seen) / p
                out.append(prev)
            else:
                prev = prev + 2 / (p + 1) * (v - prev)
                out.append(prev)
        return out

    ch = [closes[i] - closes[i - 1] for i in range(1, n)]
    rsi = [None] * n
    if n > 14:
        ag = sum(max(c, 0) for c in ch[:14]) / 14
        al = sum(max(-c, 0) for c in ch[:14]) / 14
        rsi[14] = 50 if ag + al == 0 else 100 * ag / (ag + al)
        for i in range(15, n):
            c = ch[i - 1]
            ag = (13 * ag + max(c, 0)) / 14
            al = (13 * al + max(-c, 0)) / 14
            rsi[i] = 50 if ag + al == 0 else 100 * ag / (ag + al)
    e12, e26 = ema(closes, 12), ema(closes, 26)
    macd = [a - b if b is not None else None for a, b in zip(e12, e26)]
    sig = ema(macd, 9)
    return dict(sma=sma, ema=ema(closes, 9), upper=[m + 2 * s if m is not None else None for m, s in zip(sma, sd)],
                rsi=rsi, macd=macd, signal=sig, hist=[m - s if s is not None else None for m, s in zip(macd, sig)])


@unittest.skipUnless(HAS_REAL, "Chưa có dữ liệu thật trong realtime/data")
class RealData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = own_only()

    def test_nen_khop_file_nguon(self):
        # Đối chiếu một nến hiển thị với dòng gốc trong CSV tải sau cùng.
        s = self.m.session("SSI", "2026-11-26")
        bar = next(b for b in s["bars"] if b[0] == "10:30")
        src = REAL / "data" / "lich_su_1m" / "SSI_20261121_20261127_2311.csv"
        with src.open(encoding="utf-8-sig") as f:
            row = next(r for r in csv.DictReader(f) if r["tradingDate"] == "2026/11/26 10:30:00")
        self.assertEqual(bar[1:], [float(row[k]) for k in ("open", "high", "low", "close", "volume")])

    def test_mot_phut_mot_nen_va_tong_khoi_luong(self):
        cs = self.m.candles.load("SSI")
        for day, bars in cs["by_day"].items():
            mins = [b[0] for b in bars]
            self.assertEqual(len(mins), len(set(mins)), day)
        self.assertEqual(sum(b[5] for b in cs["by_day"]["2026-11-26"]), 27800700)

    def test_anh_so_lenh_khop_ban_tin_goc(self):
        s = self.m.session("SSI", "2026-11-26")
        snap = next(r for r in s["book"] if r["m"] == "10:30")
        f = self.m.frame(snap["id"])
        bp, bv, ap, av = json.loads(f["raw"])
        self.assertEqual(snap["b"], [[float(p), int(q)] for p, q in zip(bp[:3], bv[:3])])
        self.assertEqual(snap["a"], [[float(p), int(q)] for p, q in zip(ap[:3], av[:3])])
        self.assertAlmostEqual(snap["spread"], (ap[0] - bp[0]) / ((ap[0] + bp[0]) / 2) * 1e4, places=9)
        self.assertEqual(snap["depth"], sum(bv[:3]) + sum(av[:3]))
        self.assertTrue(f["received_at"].startswith("2026-11-26T10:30:"))

    def test_25_11_truoc_10_01_la_thieu(self):
        s = self.m.session("FPT", "2026-11-25")
        cov = {c[0]: c[2] for c in s["coverage"]}
        self.assertEqual(cov["09:45"], "off")
        self.assertEqual(cov["10:30"], "ok")
        self.assertTrue(s["firstFrame"].startswith("10:01"))
        self.assertTrue(any(b[0] == "09:45" for b in s["bars"]))   # nến vẫn có

    def test_27_11_chi_co_nen(self):
        s = self.m.session("HPG", "2026-11-27")
        self.assertEqual(len(s["bars"]), 226)
        self.assertEqual(s["book"], [])

    def test_ngay_nghi_24_11(self):
        self.assertIn("2026-11-24", self.m.overview("")["holidays"])

    def test_tong_ket_ghi_moc_so_sanh(self):
        s = self.m.session("SSI", "2026-11-26")
        price = next(x for x in s["summary"] if x["key"] == "price")["text"]
        self.assertIn("so với giá đóng cửa phiên 25/11", price)
        self.assertIn("so với giá mở", price)

    def test_chi_bao_js_khop_cach_tinh_doc_lap(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Không có Node.js để chạy indicators.js")
        bars = self.m.session("FPT", "2026-11-26")["bars"]
        js = (HERE / "indicators.js").read_text(encoding="utf-8") + \
            "\nconst b=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(sessionIndicators(b)));"
        out = json.loads(subprocess.run([node, "-e", js], input=json.dumps(bars), capture_output=True, text=True, check=True).stdout)
        ref = indicators_reference([b[4] for b in bars])
        for key in ("sma", "ema", "upper", "rsi", "macd", "signal", "hist"):
            for i, (a, b) in enumerate(zip(out[key], ref[key])):
                if b is None:
                    self.assertIsNone(a, f"{key}[{i}] phải trống khi chưa đủ nến")
                else:
                    self.assertAlmostEqual(a, b, places=6, msg=f"{key}[{i}]")
        self.assertIsNone(out["sma"][18]); self.assertIsNotNone(out["sma"][19])
        self.assertIsNone(out["rsi"][13]); self.assertIsNotNone(out["rsi"][14])
        self.assertIsNone(out["signal"][32]); self.assertIsNotNone(out["signal"][33])


@unittest.skipUnless(HAS_EXTRA, "Chưa nhập dữ liệu bổ sung (realtime/nhap_du_lieu_ban.py)")
class MergedData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = D.Model(REAL)

    def test_uu_tien_du_lieu_cua_minh(self):
        own = own_only().session("SSI", "2026-11-26")["book"]
        merged = self.m.session("SSI", "2026-11-26")["book"]
        self.assertEqual([(r["m"], r["id"]) for r in own], [(r["m"], r["id"]) for r in merged])
        self.assertTrue(all(r["nguon"] == "minh" for r in merged))

    def test_lap_phut_thieu_25_11(self):
        s = self.m.session("FPT", "2026-11-25")
        bk = {r["m"]: r for r in s["book"]}
        self.assertEqual(bk["09:45"]["nguon"], "ban")
        self.assertEqual(bk["10:30"]["nguon"], "minh")
        self.assertEqual({c[0]: c[2] for c in s["coverage"]}["09:45"], "ok")

    def test_du_5_phien_va_moc_lich_su(self):
        days = [d for d in self.m.overview("")["days"] if d["coverage"] == "full"]
        self.assertGreaterEqual(len(days), 5)
        r = next(x for x in self.m.session("SSI", "2026-11-26")["book"] if x["m"] == "10:30")
        self.assertGreaterEqual(r["baseN"], 5)
        self.assertIn("ticksP75", r)

    def test_doi_chieu_cheo(self):
        cc = self.m.diagnostics()["crossCheck"]
        self.assertGreater(cc["n"], 1000)
        self.assertGreater(cc["bestPct"], 95)

    def test_gia_tham_chieu(self):
        q = self.m.session("SSI", "2026-11-26")["quote"]
        self.assertEqual(q["ref"], 19300)
        self.assertEqual(q["ref"], q["prevClose"])           # khớp mốc thay thế (nến 14:45 ngày 25/11)
        price = next(x for x in self.m.session("SSI", "2026-11-26")["summary"] if x["key"] == "price")["text"]
        self.assertIn("so với giá tham chiếu 19.300 đ", price)

    def test_khop_lenh_khop_nen(self):
        for sym in D.SYMBOLS:
            s = self.m.session(sym, "2026-11-26")
            trade = sum(r[1] for r in s["flow"] if D.continuous(r[0]))
            candle = sum(b[5] for b in s["bars"] if D.continuous(b[0]))
            self.assertLess(abs(trade - candle) / candle, .03, sym)


class MergePriority(unittest.TestCase):
    def test_phut_trung_giu_cua_minh(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "data" / "lich_su_1m").mkdir(parents=True)
            for name, base, mins in (("so_phien.sqlite3", 1, ["10:00"]), ("so_phien_ban.sqlite3", 1_000_000_000, ["10:00", "10:01"])):
                con = make_db(tmp / "data" / name)
                if name.endswith("ban.sqlite3"):
                    con.executescript("CREATE TABLE tham_chieu(day TEXT,symbol TEXT,ref REAL,ceiling REAL,floor REAL);"
                                      "CREATE TABLE khop_phut(day TEXT,symbol TEXT,minute TEXT,n INTEGER,vol INTEGER,buy INTEGER,sell INTEGER,unk INTEGER,first REAL,last REAL,high REAL,low REAL,value REAL);")
                for i, m in enumerate(mins):
                    fid = base + i
                    con.execute("INSERT INTO frames VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (fid, 1, "2026-11-25", "Sáng", "SSI", "t", None, f"2026-11-25T{m}:59+07:00", "[]",
                                 "[[19000,1],[18950,1],[18900,1]]", "[[19050,1],[19100,1],[19150,1]]", 26.0, 6, 0.0, "", 1))
                    con.execute("INSERT INTO minutes VALUES('2026-11-25','SSI',?,?)", (m, fid))
                con.commit()
                con.close()
            book = D.Model(tmp).session("SSI", "2026-11-25")["book"]
            self.assertEqual([(r["m"], r["nguon"], r["id"]) for r in book], [("10:00", "minh", 1), ("10:01", "ban", 1_000_000_001)])
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
