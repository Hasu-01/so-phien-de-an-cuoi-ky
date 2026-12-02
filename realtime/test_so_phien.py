import csv
import io
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import urlopen

import so_phien as app


def at(t,day="2026-11-20"):
    return app.datetime.fromisoformat(day+"T"+t).replace(tzinfo=app.VN)


def quote(t="09:30:00",day="2026-11-20",**updates):
    fields=dict(symbol="SSI",trading_time=day.replace("-","/")+" "+t,
                bid_prices=[24950,24900,24850],bid_volumes=[5000,4000,3000],
                ask_prices=[25050,25100,25150],ask_volumes=[4000,3000,1000])
    return SimpleNamespace(**(fields|updates))


class Capture(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=app.Store(Path(self.tmp.name)/"quotes.sqlite3")
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.store.db.close)

    def begin(self,t):
        return self.store.begin(app.session_at(t,set()),t)

    def test_schedule_handles_vietnam_boundaries_and_holiday(self):
        for t,part in [("08:59:59",None),("09:00:00","Sáng"),("11:30:00","Sáng"),("11:30:01",None),
                       ("12:59:59",None),("13:00:00","Chiều"),("14:45:00","Chiều"),("14:45:01",None)]:
            result=app.session_at(at(t).astimezone(app.timezone.utc),set())
            self.assertEqual(result and result[1],part)
        self.assertIsNone(app.session_at(at("09:30","2026-11-21"),set()))
        self.assertIsNone(app.session_at(at("09:30"),{app.date.fromisoformat("2026-11-20")}))

    def test_metrics_and_incomplete_books(self):
        self.assertEqual(app.analyze(quote())[2:5],(40,20000,.2))
        self.assertEqual(app.analyze(quote(ask_prices=[],ask_volumes=[]))[2:5],(None,None,None))
        self.assertIsNone(app.analyze(quote(ask_prices=[24500],ask_volumes=[34]))[2])

    def test_dedup_late_invalid_unknown_and_end_guard(self):
        t=at("09:30:01")
        rid=self.begin(t)
        msgs=[quote(),quote(),quote("09:29:59"),quote(bid_prices=[None]),quote(trading_time=""),
              quote(day="2026-11-19"),quote("09:30:02",bid_volumes=[4000,4000,3000])]
        for msg in msgs:
            self.store.record(rid,msg,t)
        self.store.finish("Đã chốt phiên",at("11:30:01"))
        self.store.record(rid,quote(),t)
        d=self.store.snapshot(["SSI"],"2026-11-20","SSI")
        self.assertEqual((d["count"],d["used"],d["observed"]),(7,3,1))
        self.assertEqual(d["series"][0]["depth"],19000)
        self.assertEqual(d["series"][0]["minute"],"09:30")
        self.assertEqual(d["runs"][0]["reason"],"Đã chốt phiên")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM frames WHERE quality LIKE '%đến muộn%'").fetchone()[0],1)

    def test_recovery_and_resume_after_interruption(self):
        t=at("09:30:01")
        rid=self.begin(t)
        self.store.record(rid,quote(),t)
        self.store.recover(at("09:32:01"))
        new=self.begin(at("09:33"))
        self.store.record(new,quote(),at("09:33:01"))
        self.assertEqual(self.store.db.execute("SELECT reason FROM runs WHERE id=?",(rid,)).fetchone()[0],"Dừng đột ngột")
        self.assertEqual(self.store.snapshot(["SSI"],"2026-11-20","SSI")["used"],1)

    def test_no_future_data_in_thresholds(self):
        for day in ["2026-11-11","2026-11-12","2026-11-13","2026-11-16","2026-11-17","2026-11-18","2026-11-20"]:
            t=at("09:30:01",day)
            rid=self.begin(t)
            self.store.record(rid,quote(day=day),t)
            self.store.finish("Đã chốt phiên",at("11:30:01",day))
        before=self.store.snapshot(["SSI"],"2026-11-17","SSI")["series"][0]
        after=self.store.snapshot(["SSI"],"2026-11-18","SSI")["series"][0]
        self.assertNotIn("spread_p75",before)
        self.assertEqual((after["comparison_n"],after["spread_p75"],after["depth_p25"]),(5,40,20000))

    def test_scheduler_two_sessions_no_quotes(self):
        times=iter([at("08:59"),at("09:01"),at("11:31"),at("13:00"),at("14:46")])
        state=[next(times)]
        stop=threading.Event()
        def next_tick(*_):
            try: state[0]=next(times)
            except StopIteration: stop.set()
            return stop.is_set()
        with patch.object(app,"now",lambda:state[0]),patch.object(stop,"wait",next_tick),patch.object(app,"subscribe",side_effect=next_tick):
            app.collect(None,["SSI"],self.store,set(),stop)
        d=self.store.snapshot(["SSI"],"2026-11-20","SSI")
        self.assertEqual([r["reason"] for r in d["runs"]],["Đã chốt phiên","Đã chốt phiên"])
        self.assertEqual(d["observed"],0)

    def test_http_export_and_snapshot(self):
        t=at("09:30:01")
        rid=self.begin(t)
        self.store.record(rid,quote(),t)
        with app.ThreadingHTTPServer(("127.0.0.1",0),app.handler(self.store,["SSI"])) as server:
            th=threading.Thread(target=server.serve_forever,daemon=True)
            th.start()
            base="http://127.0.0.1:"+str(server.server_port)
            try:
                with urlopen(base+"/api/session?day=2026-11-20&symbol=SSI") as response:
                    self.assertEqual(json.load(response)["series"][0]["spread"],40)
                with urlopen(base+"/export.csv?day=2026-11-20&symbol=SSI") as response:
                    rows=list(csv.DictReader(io.StringIO(response.read().decode("utf-8-sig"))))
                self.assertEqual(rows[0]["symbol"],"SSI")
                self.assertTrue(rows[0]["received_at"].endswith("+07:00"))
            finally:
                server.shutdown()
                th.join()


if __name__=="__main__":
    unittest.main()