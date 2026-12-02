import csv
from datetime import datetime, time, timedelta, timezone
from getpass import getpass
from pathlib import Path

from ssi_sdk import Auth, Config, Data
from ssi_sdk.enums import Timeframe

vn = timezone(timedelta(hours=7))
now = datetime.now(vn)
start = datetime.combine(now.date() - timedelta(days=6), time(9), vn)
end = now.replace(second=0, microsecond=0) - timedelta(seconds=1)
fmt = "%Y/%m/%d %H:%M:%S"

out = Path(__file__).resolve().parent / "data" / "lich_su_1m"
out.mkdir(parents=True, exist_ok=True)

config = Config(
    client_id=getpass("Client ID SSI: ").strip(),
    api_key=getpass("API Key: ").strip(),
    api_secret=getpass("API Secret: ").strip(),
    log_level="CRITICAL",
)

with Auth(config) as auth:
    auth.authenticate()
    with Data(auth) as data:
        for symbol in ("SSI", "HPG", "FPT"):
            try:
                bars = data.market_data.get_ohlc_all(
                    symbol, Timeframe.MINUTE_1,
                    from_date=start.strftime(fmt),
                    to_date=end.strftime(fmt),
                    ascending=True,
                )
                if not bars:
                    print(symbol, "- SSI chua tra nen trong khoang nay.")
                    continue

                path = out / f"{symbol}_{start:%Y%m%d}_{end:%Y%m%d_%H%M}.csv"
                tmp = path.with_suffix(".tmp")
                with tmp.open("w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["symbol", "tradingDate", "open", "high",
                                "low", "close", "volume"])
                    for b in bars:
                        w.writerow([b.symbol, b.trading_date, b.open_price,
                                    b.high_price, b.low_price, b.close_price,
                                    b.volume])
                tmp.replace(path)
                print(f"{symbol}: {len(bars)} nen | "
                      f"{bars[0].trading_date} -> {bars[-1].trading_date}")
                print("File:", path)
            except Exception as e:
                print(symbol, type(e).__name__,
                      "| HTTP:", getattr(e, "status_code", None),
                      "| Ma SSI:", getattr(e, "code", None))
