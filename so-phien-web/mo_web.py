"""Mở web Sổ Phiên trên máy: py -3 .\\so-phien-web\\mo_web.py

Chỉ đọc dữ liệu đã lưu trong thư mục realtime bên cạnh (CSV nến 1 phút và
SQLite sổ lệnh). Không gọi SSI, không cần thông tin xác thực. Bộ thu
realtime/so_phien_log.py có thể chạy song song: web tự đọc dữ liệu mới.
"""
import argparse
import json
import mimetypes
import re
import sqlite3
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from du_lieu import SYMBOLS, Model  # noqa: E402

STATIC = {
    "/": "index.html", "/index.html": "index.html", "/style.css": "style.css", "/tokens.css": "tokens.css", "/backgrounds.css": "backgrounds.css", "/saigon.webp": "saigon.webp", "/app.js": "app.js",
    "/chart.js": "chart.js", "/indicators.js": "indicators.js", "/mo_phong.js": "mo_phong.js", "/favicon.svg": "favicon.svg",
}
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml",
         ".woff2": "font/woff2", ".webp": "image/webp", ".woff": "font/woff", ".ttf": "font/ttf", ".json": "application/json; charset=utf-8"}
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def make_handler(model):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, mime, status=200):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def json(self, obj, status=200):
            self.send(json.dumps(obj, ensure_ascii=False, allow_nan=False).encode(), TYPES[".json"], status)

        def do_GET(self):
            url = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            day = q.get("day", "")
            if day and not DAY.fullmatch(day):
                return self.json(dict(error="Ngày không hợp lệ"), 400)
            try:
                if url.path == "/api/tong-quan":
                    return self.json(model.overview(day))
                if url.path == "/api/phien":
                    sym = q.get("symbol", "SSI")
                    if sym not in SYMBOLS or not day:
                        return self.json(dict(error="Cần mã SSI/HPG/FPT và ngày"), 400)
                    return self.json(model.session(sym, day))
                if url.path == "/api/khung":
                    if not q.get("id", "").isdigit():
                        return self.json(dict(error="Thiếu id"), 400)
                    frame = model.frame(int(q["id"]))
                    return self.json(frame or dict(error="Không tìm thấy"), 200 if frame else 404)
                if url.path == "/api/xu-huong":
                    return self.json(model.trends())
                if url.path == "/api/chan-doan":
                    return self.json(model.diagnostics())
            except (OSError, sqlite3.Error, ValueError) as exc:
                print("Lỗi đọc dữ liệu:", type(exc).__name__, exc, file=sys.stderr)
                return self.json(dict(error="Chưa đọc được dữ liệu: " + str(exc)), 503)
            name = STATIC.get(url.path)
            if name is None and (re.fullmatch(r"/fonts/[A-Za-z0-9_-]+\.(woff2|woff|ttf)", url.path)
                                 or re.fullmatch(r"/nen/[a-z0-9-]+\.svg", url.path)):
                name = url.path[1:]
            path = ROOT / name if name else None
            if not path or not path.is_file():
                return self.send(b"Not found", "text/plain; charset=utf-8", 404)
            self.send(path.read_bytes(), TYPES.get(path.suffix, mimetypes.guess_type(path.name)[0] or "application/octet-stream"))

    return Handler


def _safe(fn):
    try:
        fn()
    except Exception as exc:  # chỉ là làm nóng bộ nhớ đệm; lỗi thật sẽ báo khi gọi API
        print("Chưa tính sẵn được xu hướng:", exc, file=sys.stderr)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(description="Web phân tích Sổ Phiên (chỉ đọc dữ liệu đã lưu)")
    p.add_argument("--port", type=int, default=8766)
    p.add_argument("--realtime", type=Path, default=ROOT.parent / "realtime",
                   help="Thư mục realtime chứa data/so_phien.sqlite3 và data/lich_su_1m")
    p.add_argument("--mo-trinh-duyet", action="store_true", help="Tự mở trình duyệt")
    a = p.parse_args()
    if not (a.realtime / "data").is_dir():
        sys.exit(f"Không thấy {a.realtime / 'data'}. Đặt so-phien-web cạnh thư mục realtime của dự án.")
    model = Model(a.realtime)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(model))
    except OSError:
        sys.exit(f"Cổng {a.port} đang bận. Đóng terminal web cũ hoặc chạy với --port 8767.")
    url = f"http://127.0.0.1:{a.port}"
    print(f"Sổ Phiên · mở {url} · Ctrl+C để dừng", flush=True)
    print(f"Dữ liệu: {a.realtime.resolve() / 'data'}", flush=True)
    # Tính sẵn trang Xu hướng ở nền để lần mở đầu không phải chờ.
    threading.Thread(target=lambda: _safe(model.trends), daemon=True).start()
    if a.mo_trinh_duyet:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
