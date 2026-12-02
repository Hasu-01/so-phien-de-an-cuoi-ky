"""Ghi sổ lệnh HOSE từ SSI V3. Python 3.10+. Xem README.md."""
import argparse
import csv
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from getpass import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import logging
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
from urllib.parse import parse_qs, urlsplit

VN = timezone(timedelta(hours=7))
ROOT = Path(__file__).resolve().parent
SYMBOLS = ("SSI", "HPG", "FPT")
WINDOWS = (("Sáng", time(9), time(11, 30)), ("Chiều", time(13), time(14, 45)))


def now():
    return datetime.now(VN)


def stamp(t):
    return t.astimezone(VN).isoformat(timespec="microseconds")


def session_at(t, holidays):
    local = t.astimezone(VN)
    if local.weekday() < 5 and local.date() not in holidays:
        for part, start, end in WINDOWS:
            # Keep the connection through the final second of the auction.
            if start <= local.time().replace(microsecond=0) <= end:
                return (local.date().isoformat(), part)
    return None


def event_time(raw, received):
    if not raw:
        return None
    try:
        normalized = str(raw).strip().replace("/", "-").replace("Z", "+00:00")
        t = datetime.fromisoformat(normalized)
        return t.replace(tzinfo=VN) if t.tzinfo is None else t.astimezone(VN)
    except ValueError:
        try:
            return datetime.combine(received.date(), time.fromisoformat(str(raw)), VN)
        except ValueError:
            return None


def side(prices, volumes, descending):
    if not isinstance(prices, (tuple, list)) or not isinstance(volumes, (tuple, list)) or len(prices) != len(volumes):
        raise ValueError("lệch số mức")
    out = []
    ended = False
    for p, v in zip(prices, volumes):
        if p in (0, "0", None, "") and v in (0, "0", None, ""):
            ended = True
            continue
        p, v = float(p), float(v)
        if ended or not math.isfinite(p) or not math.isfinite(v) or p <= 0 or v < 0 or not v.is_integer():
            raise ValueError("mức giá/KL không hợp lệ")
        if out and (p >= out[-1][0] if descending else p <= out[-1][0]):
            raise ValueError("thứ tự mức giá")
        out.append([p, int(v)])
    return out


def analyze(msg):
    bid = side(msg.bid_prices, msg.bid_volumes, True)
    ask = side(msg.ask_prices, msg.ask_volumes, False)
    if not bid and not ask:
        raise ValueError("sổ lệnh rỗng")
    spread = depth = imbalance = None
    flags = []
    if bid and ask and ask[0][0] >= bid[0][0]:
        b, a = bid[0][0], ask[0][0]
        spread = (a - b) * 20000 / (a + b)
    else:
        flags.append("thiếu giá hai phía hoặc giá chéo")
    if min(len(bid), len(ask)) >= 3:
        buy = sum(q for _, q in bid[:3])
        sell = sum(q for _, q in ask[:3])
        depth = buy + sell
        imbalance = (buy-sell)/depth if depth else None
    else:
        flags.append("thiếu 3 mức mỗi phía")
    return bid, ask, spread, depth, imbalance, flags


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered)-1) * fraction
    index = int(position)
    return ordered[index] + (position-index) * (ordered[min(index+1,len(ordered)-1)]-ordered[index])


def attach_baselines(db, day, symbol, series):
    # One final observation per minute per prior observed date; never include the selected day.
    by_minute = {}
    rows = db.execute("""SELECT m.minute,f.spread,f.depth FROM minutes m JOIN frames f ON f.id=m.id
            WHERE m.symbol=? AND m.day IN (SELECT DISTINCT day FROM minutes WHERE symbol=? AND day<?
            ORDER BY day DESC LIMIT 10) AND f.spread IS NOT NULL AND f.depth IS NOT NULL""",(symbol,symbol,day))
    for minute, spread, depth in rows:
        by_minute.setdefault(minute, []).append((spread,depth))
    for row in series:
        history = by_minute.get(row["minute"], [])
        row["comparison_n"] = len(history)
        if len(history)>=5:
            row["spread_p75"] = percentile([s for s,d in history], .75)
            row["depth_p25"] = percentile([d for s,d in history], .25)


class Store:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, timeout=8, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,day TEXT,at TEXT,part TEXT,note TEXT);
            CREATE INDEX IF NOT EXISTS events_day ON events(day,id);
            CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY,day TEXT,part TEXT,opened TEXT,seen TEXT,closed TEXT,reason TEXT);
            CREATE TABLE IF NOT EXISTS frames(id INTEGER PRIMARY KEY,run INTEGER,day TEXT,part TEXT,symbol TEXT,
                source_time TEXT,event_time TEXT,received_at TEXT,raw TEXT,bids TEXT,asks TEXT,
                spread REAL,depth INTEGER,imbalance REAL,quality TEXT,usable INTEGER);
            CREATE INDEX IF NOT EXISTS frame_day ON frames(day,symbol,id);
            CREATE INDEX IF NOT EXISTS frame_event ON frames(day,symbol,usable,event_time);
            CREATE TABLE IF NOT EXISTS minutes(day TEXT,symbol TEXT,minute TEXT,id INTEGER,
                PRIMARY KEY(day,symbol,minute));
        """)
        self.last = {}
        self.active = None
        self.status = "Chờ phiên HOSE"
        self.receiving = False

    def event(self, note, t, day=None, part=""):
        self.db.execute("INSERT INTO events(day,at,part,note) VALUES(?,?,?,?)",
                        (day or t.date().isoformat(), stamp(t), part, note))
        print(t.strftime("%H:%M:%S"), note, flush=True)

    def recover(self, t):
        with self.lock, self.db:
            for r in self.db.execute("SELECT * FROM runs WHERE closed IS NULL").fetchall():
                self.db.execute("UPDATE runs SET closed=seen,reason='Dừng đột ngột' WHERE id=?", (r["id"],))
                self.event("Lần chạy trước dừng đột ngột. Mốc cuối là lúc máy còn hoạt động.", t, r["day"], r["part"])

    def begin(self, key, t):
        with self.lock, self.db:
            rid = self.db.execute("INSERT INTO runs(day,part,opened,seen) VALUES(?,?,?,?)",
                                  (*key, stamp(t), stamp(t))).lastrowid
            self.active = (rid, *key)
            self.receiving = False
            self.last.clear()
            self.event("Mở bộ thu phiên " + key[1].lower(), t, *key)
            return rid

    def mark(self, rid, note, t=None):
        t = t or now()
        with self.lock, self.db:
            if self.active and self.active[0] == rid:
                self.status = note
                self.receiving = False
                self.event(note, t, *self.active[1:])

    def pulse(self, t):
        with self.lock, self.db:
            self.db.execute("UPDATE runs SET seen=? WHERE id=?", (stamp(t), self.active[0]))

    def finish(self, reason, t):
        with self.lock, self.db:
            rid, day, part = self.active
            count = self.db.execute("SELECT COUNT(*) FROM frames WHERE run=?", (rid,)).fetchone()[0]
            self.db.execute("UPDATE runs SET closed=?,reason=? WHERE id=?", (stamp(t), reason, rid))
            self.event(f"{reason} · {part.lower()} · {count} bản tin đã ghi", t, day, part)
            self.active = None
            self.status = "Chờ phiên HOSE"
            self.receiving = False

    def record(self, rid, msg, received):
        symbol = msg.symbol.upper()
        source = str(msg.trading_time or "")
        parsed = event_time(source, received)
        raw = json.dumps([msg.bid_prices, msg.bid_volumes, msg.ask_prices, msg.ask_volumes],
                         ensure_ascii=False, default=str, separators=(",", ":"))
        with self.lock, self.db:
            if not self.active or rid != self.active[0]:
                return
            _, day, part = self.active
            if session_at(received, ()) != (day, part):
                return
            flags = []
            try:
                bid, ask, spread, depth, imbalance, flags = analyze(msg)
                usable = True
            except (ValueError, TypeError, OverflowError):
                bid, ask, spread, depth, imbalance = [], [], None, None, None
                flags.append("mức giá hoặc khối lượng không hợp lệ")
                usable = False
            event = stamp(parsed) if parsed else None
            if not parsed:
                flags.append("thiếu giờ SSI hợp lệ")
            elif session_at(parsed, ()) != (day, part):
                flags.append("giờ SSI ngoài phiên nhận")
                usable = False
            if symbol not in self.last:
                prior = self.db.execute("""SELECT event_time,raw FROM frames WHERE day=? AND symbol=?
                        AND usable=1 AND event_time IS NOT NULL ORDER BY event_time DESC,id DESC LIMIT 1""",
                                        (day, symbol)).fetchone()
                self.last[symbol] = tuple(prior) if prior else ("", "")
            high, previous = self.last[symbol]
            if usable and event and event < high:
                flags.append("đến muộn")
                usable = False
            elif usable and event and (event, raw) == (high, previous):
                flags.append("lặp liên tiếp cùng giờ và sổ")
                usable = False
            values = (rid, day, part, symbol, source, event, stamp(received), raw, json.dumps(bid),
                      json.dumps(ask), spread, depth, imbalance, " · ".join(flags), int(usable))
            fid = self.db.execute("INSERT INTO frames VALUES(NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", values).lastrowid
            if usable:
                minute = received.strftime("%H:%M")
                self.db.execute("INSERT OR REPLACE INTO minutes VALUES(?,?,?,?)", (day,symbol,minute,fid))
                if event:
                    self.last[symbol] = event, raw
            self.db.execute("UPDATE runs SET seen=? WHERE id=?", (stamp(received),rid))
            if not self.receiving:
                self.event("Đã nhận và ghi bản tin SSI đầu tiên của kết nối", received, day, part)
                self.status = "Đang nhận sổ lệnh SSI"
                self.receiving = True

    def snapshot(self, symbols, day, symbol):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            days = [r[0] for r in db.execute("SELECT DISTINCT day FROM runs ORDER BY day DESC")]
            if not day and self.status.startswith("Chế độ xem lại"):
                latest = db.execute("SELECT MAX(day) FROM frames WHERE symbol=?",(symbol,)).fetchone()[0]
                day = latest or (days[0] if days else "")
            day = day or now().date().isoformat()
            series = [dict(row) for row in db.execute("""SELECT m.minute,f.received_at,f.source_time,f.spread,
                    f.depth,f.imbalance,f.bids,f.asks,f.quality,f.part FROM minutes m JOIN frames f ON f.id=m.id
                    WHERE m.day=? AND m.symbol=? ORDER BY m.minute""", (day, symbol))]
            attach_baselines(db, day, symbol, series)
            for row in series:
                for key in ("bids","asks"):
                    row[key] = json.loads(row[key])[:3]
            count, used = db.execute("SELECT COUNT(*),COALESCE(SUM(usable),0) FROM frames WHERE day=? AND symbol=?",
                                     (day,symbol)).fetchone()
            last = db.execute("SELECT received_at,source_time,quality FROM frames WHERE day=? AND symbol=? ORDER BY id DESC LIMIT 1",
                              (day,symbol)).fetchone()
            logs = [dict(r) for r in db.execute("SELECT at,part,note FROM events WHERE day=? ORDER BY id DESC LIMIT 80",(day,))]
            runs = [dict(r) for r in db.execute("SELECT part,opened,seen,closed,reason FROM runs WHERE day=? ORDER BY id",(day,))]
            observed = db.execute("SELECT COUNT(DISTINCT day) FROM frames WHERE symbol=? AND usable=1",(symbol,)).fetchone()[0]
            historical = [r[0] for r in db.execute("SELECT DISTINCT symbol FROM frames ORDER BY symbol")]
        return dict(version=1,source="SSI FastConnect V3 · quote",today=now().date().isoformat(),day=day,
                    days=days,symbol=symbol,symbols=list(dict.fromkeys([*symbols,*historical])),series=series,
                    count=count,used=used,last=dict(last) if last else None,logs=logs,runs=runs,
                    observed=observed,status=self.status)


def subscribe(config, symbols, store, rid, stop, key, holidays, fatal):
    from ssi_sdk import Auth, Stream
    from ssi_sdk.models.streaming import QuoteMessage
    failed = threading.Event()
    active = threading.Event()
    active.set()
    pulse_at = now()
    def record(msg):
        arrived = now()
        if active.is_set() and isinstance(msg, QuoteMessage) and msg.symbol in symbols:
            try:
                store.record(rid, msg, arrived)
            except sqlite3.Error:
                fatal.set()
                stop.set()
    def connection(event):
        if not active.is_set():
            return
        notes = {"disconnected":"Mất kết nối · chờ SDK nối lại","reconnected":"Đã nối lại · chờ bản tin mới",
                 "failed":"Kết nối thất bại · cần xác thực lại"}
        if event.state in notes:
            store.mark(rid, notes[event.state])
        if event.state == "failed":
            failed.set()
    try:
        with Auth(config) as auth:
            print('[1/3] Dang xin token SSI...', flush=True)
            try:
                auth.authenticate()
            except Exception as err:
                print("CHI TIET:", type(err).__name__, "| HTTP:", getattr(err, "status_code", None), "| Ma SSI:", getattr(err, "code", None), flush=True)
                raise
            print('[1/3] OK - SSI da cap token.', flush=True)
            with Stream(auth) as stream:
                ws = stream.streaming
                ws.on_connection = connection
                ws.on_data = record
                print('[2/3] Dang mo WebSocket...', flush=True)
                try:
                    ws.connect()
                except Exception as err:
                    print("CHI TIET:", type(err).__name__, "| HTTP:", getattr(err, "status_code", None), "| Ma SSI:", getattr(err, "code", None), flush=True)
                    raise
                print('[2/3] OK - da mo WebSocket.', flush=True)
                if session_at(now(), holidays) != key or stop.is_set():
                    return
                store.mark(rid, "Đã kết nối · đang đăng ký sổ lệnh")
                print('[3/3] Dang dang ky so lenh...', flush=True)
                try:
                    ws.subscribe_symbol_quote(list(symbols))
                except Exception as err:
                    print("CHI TIET:", type(err).__name__, "| HTTP:", getattr(err, "status_code", None), "| Ma SSI:", getattr(err, "code", None), flush=True)
                    raise
                print('[3/3] Da gui dang ky, dang cho ban tin.', flush=True)
                with store.lock:
                    if not store.receiving:
                        store.mark(rid, "Đã gửi đăng ký · chờ bản tin SSI")
                while not stop.is_set() and session_at(now(), holidays) == key:
                    if failed.wait(0.5):
                        raise ConnectionError()
                    if (now()-pulse_at).total_seconds() >= 10:
                        store.pulse(now())
                        pulse_at = now()
                active.clear()
    finally:
        active.clear()


def collect(config, symbols, store, holidays, stop):
    fatal = threading.Event()
    store.recover(now())
    try:
        while not stop.is_set():
            key = session_at(now(), holidays)
            if not key:
                t = now()
                store.status = "Ngày nghỉ HOSE" if t.weekday()>=5 or t.date() in holidays else ("Nghỉ giữa phiên" if time(11,30)<t.time()<time(13) else "Chờ phiên HOSE")
                stop.wait(0.5)
                continue
            rid = store.begin(key, now())
            retry = 5
            try:
                while not stop.is_set() and session_at(now(),holidays) == key:
                    store.mark(rid, "Đang xác thực SSI V3")
                    try:
                        subscribe(config,symbols,store,rid,stop,key,holidays,fatal)
                    except sqlite3.Error:
                        raise
                    except Exception as exc:
                        retry = max(30,retry) if "RateLimit" in type(exc).__name__ else retry
                        if "Auth" in type(exc).__name__:
                            retry = max(retry, 300)
                        store.mark(rid, f"Lỗi {type(exc).__name__} · thử lại sau {retry} giây")
                        for _ in range(retry):
                            if stop.wait(1) or session_at(now(),holidays) != key:
                                break
                        retry = min(max(120, retry),retry*2)
            except KeyboardInterrupt:
                stop.set()
            finally:
                if fatal.is_set():
                    reason = "Lỗi ghi SQLite"
                elif stop.is_set():
                    reason = "Người dùng dừng bộ thu"
                else:
                    reason = "Đã chốt phiên"
                store.finish(reason,now())
    except Exception as exc:
        fatal.set()
        print("Bộ thu đã dừng:", type(exc).__name__, flush=True)
    if fatal.is_set():
        store.status = "Bộ thu đã dừng do lỗi · kiểm tra terminal và dung lượng đĩa"


def handler(store, symbols):
    class Dashboard(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            day = query.get("day", [""])[0]
            symbol = query.get("symbol", [symbols[0]])[0]
            try:
                if day:
                    date.fromisoformat(day)
                if not re.fullmatch("[A-Z0-9]{1,10}", symbol):
                    raise ValueError()
            except ValueError:
                self.send_error(400)
                return
            if url.path == "/":
                body = (ROOT/"dashboard.html").read_bytes()
                mime = "text/html; charset=utf-8"
            elif url.path == "/api/session":
                body = json.dumps(store.snapshot(symbols,day,symbol),ensure_ascii=False).encode()
                mime = "application/json; charset=utf-8"
            elif url.path == "/export.csv":
                self.send_response(200)
                self.send_header("Content-Type","text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{symbol}-{day or now().date()}-quotes.csv"')
                self.end_headers()
                self.wfile.write(b"\xef\xbb\xbf")
                with closing(sqlite3.connect(store.path)) as db:
                    rows = db.execute("SELECT * FROM frames WHERE day=? AND symbol=? ORDER BY id",
                                      (day or now().date().isoformat(), symbol))
                    line = io.StringIO()
                    writer = csv.writer(line)
                    writer.writerow([c[0] for c in rows.description])
                    for row in rows:
                        writer.writerow(row)
                        if line.tell()>32768:
                            self.wfile.write(line.getvalue().encode())
                            line.seek(0)
                            line.truncate()
                    self.wfile.write(line.getvalue().encode())
                return
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type",mime)
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Dashboard


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols", nargs="+", choices=SYMBOLS, default=list(SYMBOLS))
    p.add_argument("--replay", action="store_true", help="Xem lại SQLite, không kết nối SSI")
    p.add_argument("--db", type=Path, default=ROOT/"data"/"so_phien.sqlite3")
    p.add_argument("--holidays", type=Path, default=ROOT/"ngay_nghi.txt")
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args()
    symbols = tuple(dict.fromkeys(args.symbols))
    holidays = set()
    if args.holidays.exists():
        for line in args.holidays.read_text(encoding="utf-8-sig").splitlines():
            value = line.partition("#")[0].strip()
            if value:
                holidays.add(date.fromisoformat(value))
    config = None
    if not args.replay:
        try:
            from ssi_sdk import Config
        except ImportError:
            p.exit(1,"Cài SDK bằng lệnh: py -3 -m pip install ssi-sdk==3.3.2\n")
        def secret(name, label):
            value = (os.environ.get(name) or getpass(label + " (nhập ẩn): ")).strip()
            if not value:
                p.exit(1, "Thiếu " + label + "\n")
            return value
        config = Config(client_id=secret("SSI_CLIENT_ID","Client ID SSI"), api_key=secret("SSI_API_KEY","API Key"),
                        api_secret=secret("SSI_API_SECRET","API Secret"),log_level="CRITICAL",timeout_ms=12000)
    store = Store(args.db)
    stop = threading.Event()
    try:
        server = ThreadingHTTPServer(("127.0.0.1",args.port),handler(store,symbols))
    except OSError:
        p.exit(1, "Cổng đang bận. Nếu bộ thu đã chạy, mở lại địa chỉ trong terminal đó.\n")
    if args.replay:
        store.status = "Chế độ xem lại · bộ thu đang tắt"
    print(f"Mở http://127.0.0.1:{server.server_port} · {store.status}\nSQLite: {args.db.resolve()}",flush=True)
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:
        if args.replay:
            stop.wait()
        else:
            collect(config,symbols,store,holidays,stop)
    except KeyboardInterrupt:
        stop.set()
    finally:
        stop.set()
        server.shutdown()
        server.server_close()
        store.db.close()


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    main()
