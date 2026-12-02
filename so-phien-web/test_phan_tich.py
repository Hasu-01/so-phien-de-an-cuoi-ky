"""Kiểm thử lớp logic tài chính (phan_tich.py) và bản xuất tĩnh.

Chạy: py -3 -m unittest discover -s so-phien-web -p "test_*.py" -v
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import phan_tich as P  # noqa: E402

REAL = HERE.parent / "realtime"
HAS_REAL = (REAL / "data" / "so_phien.sqlite3").is_file()

BIDS = [[19000, 172600], [18950, 187400], [18900, 589000]]
ASKS = [[19050, 82600], [19100, 44400], [19150, 73000]]


def hhmm(n):
    return f"{n // 60:02d}:{n % 60:02d}"


def minutes(start="09:15", count=60):
    h, m = map(int, start.split(":"))
    return [hhmm(h * 60 + m + i) for i in range(count)]


class MoPhong(unittest.TestCase):
    def test_tinh_tay_mua_100k(self):
        # 82.600 @ 19.050 + 17.400 @ 19.100 → VWAP 19.058,7; giá giữa 19.025 → 17,69 bps
        r = P.mo_phong(BIDS, ASKS, "mua", 100000)
        self.assertEqual(r["filled"], 100000)
        self.assertEqual(r["levels"], [[19050, 82600], [19100, 17400]])
        self.assertAlmostEqual(r["vwap"], 19058.7)
        self.assertAlmostEqual(r["slipMid"], (19058.7 - 19025) / 19025 * 1e4)
        self.assertAlmostEqual(r["slipBest"], (19058.7 - 19050) / 19050 * 1e4)

    def test_ban_di_phia_mua(self):
        r = P.mo_phong(BIDS, ASKS, "ban", 200000)
        self.assertEqual(r["levels"], [[19000, 172600], [18950, 27400]])
        self.assertGreater(r["slipMid"], 0)          # bán thấp hơn giá giữa là chi phí dương

    def test_vuot_3_muc_khong_ngoai_suy(self):
        r = P.mo_phong(BIDS, ASKS, "mua", 300000)
        self.assertEqual(r["filled"], 200000)        # tổng phía bán 3 mức
        self.assertEqual(r["unfilled"], 100000)
        self.assertEqual(len(r["levels"]), 3)

    def test_mot_muc_bang_spread_nua(self):
        # Khớp hết ở giá bán tốt nhất → trượt giá so với giá giữa = nửa spread
        r = P.mo_phong(BIDS, ASKS, "mua", 1000)
        self.assertAlmostEqual(r["slipMid"], 26.2812089 / 2, places=5)
        self.assertEqual(r["slipBest"], 0)

    def test_dau_vao_sai(self):
        with self.assertRaises(ValueError):
            P.mo_phong(BIDS, ASKS, "mua", 0)
        with self.assertRaises(ValueError):
            P.mo_phong(BIDS, ASKS, "x", 100)
        self.assertFalse(P.mo_phong(BIDS, ASKS, "mua", 150)["lotOk"])

    def test_ban_js_khop_ban_python(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Không có Node.js")
        cases = [("mua", q) for q in (100, 1000, 82600, 100000, 200000, 350000)] + [("ban", q) for q in (100, 172600, 500000, 1000000)]
        script = (HERE / "mo_phong.js").read_text(encoding="utf-8") + \
            f"\nconst b={json.dumps(BIDS)},a={json.dumps(ASKS)},c={json.dumps(cases)};" \
            "process.stdout.write(JSON.stringify(c.map(([s,q])=>moPhong(b,a,s,q))));"
        out = json.loads(subprocess.run([node, "-e", script], capture_output=True, text=True, check=True).stdout)
        for (side, qty), j in zip(cases, out):
            p = P.mo_phong(BIDS, ASKS, side, qty)
            for k in ("filled", "unfilled", "levels"):
                self.assertEqual(j[k], p[k], (side, qty, k))
            for k in ("vwap", "slipMid", "slipBest", "value"):
                self.assertAlmostEqual(j[k], p[k], places=6, msg=(side, qty, k))


def book_rows(ms, spread_ticks=1, depth=100000, imb=0.2, price=19000):
    out = []
    for m in ms:
        t = spread_ticks(m) if callable(spread_ticks) else spread_ticks
        d = depth(m) if callable(depth) else depth
        i = imb(m) if callable(imb) else imb
        out.append(dict(m=m, ticks=t, spread=t * 50 / price * 1e4, depth=d, imb=i))
    return out


class CanhBao(unittest.TestCase):
    def test_spread_can_keo_dai_2_phut(self):
        ms = minutes("10:00", 40)
        one = P.canh_bao([], book_rows(ms, lambda m: 2 if m == "10:20" else 1))
        two = P.canh_bao([], book_rows(ms, lambda m: 2 if m in ("10:20", "10:21") else 1))
        three = P.canh_bao([], book_rows(ms, lambda m: 3 if m == "10:20" else 1))
        self.assertEqual([a for a in one if a["type"] == "spread"], [])
        s2 = [a for a in two if a["type"] == "spread"]
        self.assertEqual((s2[0]["start"], s2[0]["end"], s2[0]["severity"]), ("10:20", "10:21", "vừa"))
        self.assertEqual([a["severity"] for a in three if a["type"] == "spread"], ["cao"])

    def test_khong_xet_ato_atc(self):
        ms = minutes("09:00", 15) + minutes("14:30", 15)
        self.assertEqual(P.canh_bao([], book_rows(ms, 5)), [])

    def test_do_sau_can_du_lich_su(self):
        ms = minutes("09:15", 30)
        # 10 phút đầu đã mỏng nhưng chưa đủ 20 quan sát → không báo
        rows = book_rows(ms, depth=lambda m: 10 if m < "09:25" else 100000)
        self.assertEqual([a for a in P.canh_bao([], rows) if a["type"] == "depth"], [])
        rows = book_rows(ms, depth=lambda m: 100000 + 1000 * (ms.index(m) % 7) if m < "09:40" else 20000)
        dep = [a for a in P.canh_bao([], rows) if a["type"] == "depth"]
        self.assertEqual(dep[0]["start"], "09:40")
        self.assertEqual(dep[0]["severity"], "cao")    # < 1/2 P10

    def test_khong_nhin_truoc(self):
        """Cắt bỏ dữ liệu tương lai không được làm đổi cảnh báo đã có ở quá khứ."""
        if not HAS_REAL:
            self.skipTest("Chưa có dữ liệu thật")
        import du_lieu as D
        s = D.Model(REAL).session("FPT", "2026-11-26")
        full = P.canh_bao(s["bars"], s["book"])
        for cut in ("10:30", "11:00", "13:45"):
            part = P.canh_bao([b for b in s["bars"] if b[0] <= cut], [r for r in s["book"] if r["m"] <= cut])
            # mọi cảnh báo KẾT THÚC trước mốc cắt phải giống hệt
            a = [(e["type"], e["start"], e["end"], e["severity"]) for e in full if e["end"] < cut]
            b = [(e["type"], e["start"], e["end"], e["severity"]) for e in part if e["end"] < cut]
            self.assertEqual(a, b, cut)

    def test_khoi_luong_dot_bien(self):
        ms = minutes("09:16", 40)
        bars = [[m, 100, 100, 100, 100, 50000 + (i % 5) * 1000] for i, m in enumerate(ms)]
        bars[30][5] = 2000000
        vol = [a for a in P.canh_bao(bars, []) if a["type"] == "volume"]
        self.assertEqual([a["start"] for a in vol], [ms[30]])

    def test_gia_doi_nhanh_theo_bien_dong_rieng(self):
        ms = minutes("09:16", 40)
        closes = [45000 + (50 if i % 2 else 0) for i in range(40)]   # dao động 1 bước mỗi phút
        closes[30] = closes[29] + 200                                  # 4 bước
        bars = [[m, c, c, c, c, 1000] for m, c in zip(ms, closes)]
        jumps = [a for a in P.canh_bao(bars, []) if a["type"] == "jump"]
        self.assertEqual([a["start"] for a in jumps], [ms[30]])
        # Nếu mã vốn dao động 3 bước mỗi phút thì 4 bước không còn bất thường
        closes = [45000 + (150 if i % 2 else 0) for i in range(40)]
        closes[30] = closes[29] + 200
        bars = [[m, c, c, c, c, 1000] for m, c in zip(ms, closes)]
        self.assertEqual([a for a in P.canh_bao(bars, []) if a["type"] == "jump"], [])


class DanhGia(unittest.TestCase):
    def test_ty_le_so_voi_nen(self):
        ms = minutes("09:15", 60)
        bars = [[m, 19000, 19000, 19000, 19000, 1000] for m in ms]
        for i in range(31, 36):                      # sau 09:45 giá đi 5 bước
            bars[i] = [ms[i]] + [19000 + 50 * (i - 30)] * 4 + [1000]
        book = book_rows(ms)
        alerts = [dict(type="volume", start=ms[30])]
        r = P.danh_gia([dict(bars=bars, book=book, alerts=alerts)])
        row = next(x for x in r["rows"] if x["type"] == "volume")
        self.assertEqual(row["n"], 1)
        self.assertGreater(row["move"]["mean"], 1)   # biến động sau cảnh báo cao hơn nền
        self.assertAlmostEqual(row["spread"]["mean"], 1.0)


@unittest.skipUnless(HAS_REAL, "Chưa có dữ liệu thật")
class BanTinh(unittest.TestCase):
    def test_xuat_tinh_du_tep(self):
        out = Path(tempfile.mkdtemp()) / "dist"
        try:
            subprocess.run([sys.executable, str(HERE / "xuat_tinh.py"), "--realtime", str(REAL), "--out", str(out)], check=True, capture_output=True)
            self.assertIn("window.SP_STATIC", (out / "index.html").read_text(encoding="utf-8"))
            s = json.loads((out / "data" / "phien" / "2026-11-26_SSI.json").read_text(encoding="utf-8"))
            self.assertEqual(len(s["bars"]), 226)
            k = json.loads((out / "data" / "khung" / "2026-11-26_SSI.json").read_text(encoding="utf-8"))
            self.assertIn(str(s["book"][0]["id"]), k)
            self.assertFalse(list(out.rglob("*.sqlite3")))      # không đưa SQLite gốc lên host
            self.assertTrue((out / "data" / "xu-huong.json").is_file())
        finally:
            shutil.rmtree(out.parent)


if __name__ == "__main__":
    unittest.main(verbosity=2)
