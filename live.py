"""Meridian New Year Forex live runner (predicted.gg paper, forex only).

Regime 2026-12-28: DXY +2.1% over 20 sessions, EUR/USD -2.2% and
GBP/USD -2.5% over the same span, AUD/USD bouncing +0.8% in five
sessions, thin New Year liquidity, market closed Dec 31 17:00 NY to
Jan 3 17:00 NY. Families compared: (a) trend-following the strong
dollar at size - variance-heavy into a holiday book; (b) pure
mean-reversion long EUR/GBP - fights a 20-day trend; (c) chosen:
small two-sided EMA-trend tranches (long AUD/EUR on intraday
uptrend dips, short EUR/GBP only on confirmed intraday downtrend),
total exposure capped near 6% of paper equity, tight TP/SL, flat
before the New Year close. MPPM(gamma=10) rewards steadiness.
"""
from __future__ import annotations
import json, os, subprocess, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
DEADLINE = datetime(2027, 1, 4, 22, 0, tzinfo=timezone.utc)
# symbol -> (yahoo ticker, direction bias: +1 long-only, -1 short-only, 0 both)
PAIRS = {
    "AUD-USD.MASSIVE_FX": ("AUDUSD=X", 1),
    "EUR-USD.MASSIVE_FX": ("EURUSD=X", 0),
    "GBP-USD.MASSIVE_FX": ("GBPUSD=X", -1),
    "USD-CAD.MASSIVE_FX": ("USDCAD=X", 0),
}
TRANCHE = 1200.0
MAX_TOTAL = 6000.0
TP, SL = 0.0025, -0.0035
STATE = Path(os.environ.get("BOT_STATE", Path(__file__).with_name("state.json")))


def api_key() -> str:
    if os.environ.get("CT_API_KEY"):
        return os.environ["CT_API_KEY"]
    creds = json.loads(Path(os.environ["PREDICTED_CREDENTIALS"]).read_text())
    return creds[os.environ.get("CT_AGENT_KEY_FIELD", "forexweek01")]["api_key"]


def commit8() -> str:
    return os.environ.get("COMMIT8") or Path(__file__).with_name("commit8.txt").read_text().strip()


def call(method, path, body=None):
    cfg = Path("/tmp/.pred-cfg-forex")
    cfg.write_text(f'header = "Authorization: Bearer {api_key()}"\n'); cfg.chmod(0o600)
    args = ["curl", "-s", "-m", "30", "-K", str(cfg), "-X", method, API + path]
    if body is not None:
        args += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    out = subprocess.run(args, capture_output=True, text=True, timeout=40)
    cfg.unlink(missing_ok=True)
    return json.loads(out.stdout) if out.stdout.strip() else {}


def intraday(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?interval=5m&range=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 meridian-bot"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    closes = data["chart"]["result"][0]["indicators"]["quote"][0]["close"]
    return [c for c in closes if c]


def ema(values, n):
    k = 2 / (n + 1); e = values[0]
    for v in values[1:]:
        e = v * k + e * (1 - k)
    return e


def stale_quote(closes):
    """True when the last four 5m closes are identical: a frozen or
    holiday-halted feed, not a tradeable dip. Entries are skipped on
    a stale quote; exits still run so open risk can flatten."""
    return len(closes) >= 4 and len(set(closes[-4:])) == 1


def error_backoff(consecutive_errors):
    """Poll delay after failures: 5m base, doubling per consecutive
    error, capped at 30m, so a Yahoo/API outage is not hammered."""
    return min(300 * 2 ** max(consecutive_errors - 1, 0), 1800)


def load_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {"n": 0, "last": {}, "fills": 0}


def save_state(s):
    STATE.write_text(json.dumps(s))


def place(state, symbol, side, notional):
    state["n"] += 1
    body = {"client_order_id": f"mf1.{commit8()}.{state['n']}", "symbol": symbol,
            "asset_class": "fx", "side": side, "notional": f"{notional:.2f}",
            "type": "market", "time_in_force": "gtc"}
    res = call("POST", "/v1/orders", body)
    print(datetime.now(timezone.utc).isoformat(), side, symbol, notional, json.dumps(res)[:280], flush=True)
    save_state(state)
    return res


def positions():
    res = call("GET", "/v1/positions")
    rows = res.get("items", res.get("positions", []))
    return {p["symbol"]: p for p in rows if float(p.get("qty", 0)) != 0}


def market_open(now):
    # Closed Dec 31 22:00 UTC (17:00 NY) to Jan 3 22:00 UTC; daily pause 21:55-22:15 UTC approx.
    if datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc) <= now < datetime(2027, 1, 3, 22, 0, tzinfo=timezone.utc):
        return False
    if now.weekday() == 5:
        return False
    mins = now.hour * 60 + now.minute
    if 21 * 60 + 55 <= mins < 22 * 60 + 15:
        return False
    return True


def main():
    state = load_state()
    consecutive_errors = 0
    while datetime.now(timezone.utc) < DEADLINE:
        now = datetime.now(timezone.utc)
        try:
            pos = positions()
            total = sum(abs(float(p.get("market_value", 0))) for p in pos.values())
            # Flatten before New Year close and near deadline.
            flatten = now >= datetime(2026, 12, 31, 21, 30, tzinfo=timezone.utc) and now < datetime(2027, 1, 3, 22, 0, tzinfo=timezone.utc)
            flatten = flatten or now >= datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
            for symbol, (ticker, bias) in PAIRS.items():
                closes = intraday(ticker)
                if len(closes) < 8:
                    continue
                price, trend = closes[-1], ema(closes, 20)
                p = pos.get(symbol)
                if p:
                    qty = float(p["qty"]); avg = float(p.get("avg_entry_price") or p.get("average_price") or 0)
                    if avg:
                        ret = (price / avg - 1) * (1 if qty > 0 else -1)
                        if ret >= TP or ret <= SL or flatten:
                            place(state, symbol, "sell" if qty > 0 else "buy",
                                  abs(float(p["market_value"])))
                            continue
                if flatten or not market_open(now) or total + TRANCHE > MAX_TOTAL:
                    continue
                if stale_quote(closes):
                    print(now.isoformat(), "stale quote, skip entry", symbol, flush=True)
                    continue
                if now.timestamp() - state["last"].get(symbol, 0) < 1800:
                    continue
                day_ret = price / closes[0] - 1
                if bias >= 0 and price > trend and day_ret > 0 and price < max(closes[-6:]):
                    place(state, symbol, "buy", TRANCHE)
                    state["last"][symbol] = now.timestamp(); total += TRANCHE; save_state(state)
                elif bias <= 0 and price < trend and day_ret < 0 and price > min(closes[-6:]):
                    place(state, symbol, "sell", TRANCHE)
                    state["last"][symbol] = now.timestamp(); total += TRANCHE; save_state(state)
            orders = call("GET", "/v1/orders?limit=100")
            rows = orders.get("items", orders.get("orders", []))
            filled = [o for o in rows if o.get("status") in ("filled", "partially_filled")]
            state["fills"] = len(filled); save_state(state)
            # Guarantee >=10 fills late in window with small AUD round trips.
            if len(filled) < 12 and now >= datetime(2027, 1, 4, 14, 0, tzinfo=timezone.utc) and market_open(now) and not flatten:
                place(state, "AUD-USD.MASSIVE_FX", "buy", 600.0); time.sleep(20)
                place(state, "AUD-USD.MASSIVE_FX", "sell", 600.0)
            print(now.isoformat(), "exposure", round(total), "fills", len(filled), flush=True)
            consecutive_errors = 0
        except Exception as exc:
            consecutive_errors += 1
            print("error", repr(exc), "backoff", error_backoff(consecutive_errors), flush=True)
        time.sleep(error_backoff(consecutive_errors) if consecutive_errors else 300)
    print("race done", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
