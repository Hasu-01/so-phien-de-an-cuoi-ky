"""Xuất bản tĩnh của web Sổ Phiên để đưa lên hosting (Netlify, GitHub Pages, Cloudflare Pages...).

    py -3 .\\so-phien-web\\xuat_tinh.py            → tạo thư mục so-phien-web\\dist
    py -3 .\\so-phien-web\\xuat_tinh.py --out D:\\web

Bản tĩnh chứa giao diện và các file JSON đã tính sẵn từ CSV + SQLite; không chứa SQLite gốc,
không chứa khóa API, không cần Python khi xem. Mọi tính toán của web giống hệt bản chạy trên máy
vì JSON được tạo bằng chính du_lieu.py / phan_tich.py.
"""
import argparse
import json
import shutil
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from du_lieu import SYMBOLS, VN, Model  # noqa: E402

ASSETS = ["index.html", "tokens.css", "style.css", "backgrounds.css", "app.js", "chart.js", "indicators.js",
          "mo_phong.js", "favicon.svg", "saigon.webp"]
FOLDERS = ["fonts", "nen"]


def dump(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def build(realtime: Path, out: Path):
    model = Model(realtime)
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    for name in ASSETS:
        shutil.copy2(ROOT / name, out / name)
    for folder in FOLDERS:
        shutil.copytree(ROOT / folder, out / folder)

    built = datetime.now(VN).isoformat(timespec="seconds")
    static_status = dict(live=False, day=None, text="Bản tĩnh · dữ liệu xuất lúc " + built[11:16] + " " + built[8:10] + "/" + built[5:7])
    overview = model.overview("")
    days = [d["day"] for d in overview["days"]]
    count = 0
    for day in [""] + days:
        ov = model.overview(day)
        ov["status"] = static_status
        dump(out / "data" / "tong-quan" / f"{day or 'mac-dinh'}.json", ov)
        count += 1
    frames = 0
    for day in days:
        for sym in SYMBOLS:
            s = model.session(sym, day)
            dump(out / "data" / "phien" / f"{day}_{sym}.json", s)
            count += 1
            ids = [r["id"] for r in s["book"]]
            if ids and model.has_book():
                with closing(model.connect()) as con:
                    rows = {}
                    for i in range(0, len(ids), 500):
                        chunk = ids[i:i + 500]
                        q = "SELECT id,run,day,part,symbol,source_time,event_time,received_at,raw,bids,asks,spread,depth,imbalance,quality,usable,nguon FROM frames WHERE id IN (%s)" % ",".join("?" * len(chunk))
                        for r in con.execute(q, chunk):
                            rows[r["id"]] = dict(r)
                dump(out / "data" / "khung" / f"{day}_{sym}.json", rows)
                frames += len(rows)
    dump(out / "data" / "xu-huong.json", model.trends())
    dump(out / "data" / "chan-doan.json", model.diagnostics())
    count += 2

    # Đánh dấu chế độ tĩnh cho app.js
    html = (out / "index.html").read_text(encoding="utf-8")
    marker = '<script src="./indicators.js" defer></script>'
    html = html.replace(marker, f'<script>window.SP_STATIC={json.dumps(dict(builtAt=built, days=days))};</script>\n' + marker)
    (out / "index.html").write_text(html, encoding="utf-8")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"Đã xuất {count} tệp dữ liệu, {frames} bản tin gốc, {len(days)} phiên → {out}  ({size / 1048576:.1f} MB)")
    print("Mở thử: py -3 -m http.server 8080 --directory", out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--realtime", type=Path, default=ROOT.parent / "realtime")
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    a = p.parse_args()
    if not (a.realtime / "data").is_dir():
        sys.exit(f"Không thấy {a.realtime / 'data'}")
    try:
        build(a.realtime, a.out)
    except sqlite3.Error as exc:
        sys.exit(f"Lỗi đọc SQLite: {exc}. Nếu bộ thu đang chạy, chờ hết phiên rồi xuất lại.")


if __name__ == "__main__":
    main()
