"""Kiểm thử nhập dữ liệu bổ sung: py -3 -m unittest discover -s realtime -p "test_*.py" """
import csv
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEAD = ["recv_time", "time", "symbol"] + [f"{s}{i}_{k}" for s in ("bid", "ask") for i in range(1, 11) for k in ("price", "vol")]


def quote(recv, t, sym, bids, asks):
    row = {"recv_time": recv, "time": t, "symbol": sym}
    for side, lv in (("bid", bids), ("ask", asks)):
        for i, (p, v) in enumerate(lv, 1):
            row[f"{side}{i}_price"], row[f"{side}{i}_vol"] = p, v
    return row


B = [(19000, 100), (18950, 200), (18900, 300), (18850, 400)]
A = [(19050, 150), (19100, 250), (19150, 350)]


class NhapDuLieu(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        day = self.tmp / "data" / "2026-11-18"
        day.mkdir(parents=True)
        rows = [
            quote("2026-11-18T08:59:50+07:00", "2026/11/18 08:59:50", "SSI", B, A),        # ngoài giờ phiên → bỏ
            quote("2026-11-18T09:20:10+07:00", "2026/11/18 09:20:10", "SSI", B, A),        # hợp lệ
            quote("2026-11-18T09:20:11+07:00", "2026/11/18 09:20:10", "SSI", B, A),        # lặp cùng giờ + sổ
            quote("2026-11-18T09:20:40+07:00", "2026/11/18 09:20:05", "SSI", B, A),        # đến muộn (giờ SSI lùi)
            quote("2026-11-18T09:20:45+07:00", "2026/11/18 09:20:45", "SSI", [(19000, 100), (19050, 5)], A),  # sai thứ tự giá
            quote("2026-11-18T09:20:50+07:00", "2026/11/18 09:20:50", "SSI", B, [(19050, 999)] + A[1:]),  # hợp lệ, cuối phút
            quote("2026-11-18T09:20:55+07:00", "2026/11/18 09:20:55", "VNM", B, A),        # mã không theo dõi
        ]
        with (day / "quote_09h.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, HEAD)
            w.writeheader()
            w.writerows(rows)
        with (day / "masterdata.csv").open("w", newline="", encoding="utf-8") as f:
            f.write("board,symbol,tradingDate,ceiling,floor,refPrice\nHOSE,SSI,2026/11/18,21200,18500,19850\nHNX,SSI,2026/11/18,1,1,1\n")
        with (day / "trade.csv").open("w", newline="", encoding="utf-8") as f:
            f.write("recv_time,time,symbol,price,volume,total_volume,side,open,high,low,avg_price\n"
                    "x,2026/11/18 09:20:01.000,SSI,19050,1000,1000,B,0,0,0,0\n"
                    "x,2026/11/18 09:20:30.000,SSI,19000,400,1400,S,0,0,0,0\n"
                    "x,2026/11/18 09:15:00.000,SSI,19000,700,2100,,0,0,0,0\n"
                    "x,2026/11/18 09:20:31.000,VNXALLSHARE,2671.78,5,1,,0,0,0,0\n")
        self.out = self.tmp / "ban.sqlite3"
        subprocess.run([sys.executable, str(HERE / "nhap_du_lieu_ban.py"), str(self.tmp / "data"), "--out", str(self.out)],
                       check=True, capture_output=True)
        self.db = sqlite3.connect(self.out)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp)

    def test_loc_va_co_chat_luong(self):
        rows = self.db.execute("SELECT received_at,usable,quality FROM frames ORDER BY id").fetchall()
        self.assertEqual(len(rows), 5)                          # bỏ 08:59:50 và VNM
        flags = [r[2] for r in rows]
        self.assertEqual([r[1] for r in rows], [1, 0, 0, 0, 1])
        self.assertIn("lặp liên tiếp", flags[1])
        self.assertIn("đến muộn", flags[2])
        self.assertIn("không hợp lệ", flags[3])

    def test_anh_cuoi_phut_va_chi_so_3_muc(self):
        fid, = self.db.execute("SELECT id FROM minutes WHERE day='2026-11-18' AND symbol='SSI' AND minute='09:20'").fetchone()
        self.assertGreaterEqual(fid, 1_000_000_000)             # id không trùng bộ thu chính
        bids, asks, spread, depth, imb, raw = self.db.execute(
            "SELECT bids,asks,spread,depth,imbalance,raw FROM frames WHERE id=?", (fid,)).fetchone()
        self.assertEqual(len(json.loads(bids)), 3)              # chỉ số dùng 3 mức dù nguồn có 4
        self.assertEqual(json.loads(raw)[0][3], "18850")        # bản gốc giữ đủ mức
        self.assertAlmostEqual(spread, 50 * 20000 / (19000 + 19050))
        self.assertEqual(depth, (100 + 200 + 300) + (999 + 250 + 350))
        self.assertAlmostEqual(imb, (600 - 1599) / 2199)

    def test_tham_chieu_va_khop(self):
        self.assertEqual(self.db.execute("SELECT ref,ceiling,floor FROM tham_chieu").fetchall(), [(19850, 21200, 18500)])
        rows = self.db.execute("SELECT minute,vol,buy,sell,unk FROM khop_phut ORDER BY minute").fetchall()
        self.assertEqual(rows, [("09:15", 700, 0, 0, 700), ("09:20", 1400, 1000, 400, 0)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
