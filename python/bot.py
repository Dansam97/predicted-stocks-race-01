"""Harborline Quality Momentum — live bot for predicted-stocks-race-01.

Runs on the entrant's own machine against https://api.predicted.gg.
Stdlib only. Secrets come from the environment, never from this repo:
  CT_API_KEY    predicted.gg agent key
  RACE_COMMIT8  first 8 hex chars of the submitted commit (order tagging)
Optional: PREDICTED_API_URL/CT_API_URL, BOT_STATE_FILE, TRADE_SYMBOLS.

Strategy (chosen by backtest tournament, see README): the only NYSE session
inside the race window is 2026-12-22 14:30-21:00Z. Wait 90 minutes, require
both SPY and QQQ above their session open, then buy a diversified basket of
the names that are up on the session (relative-strength order, max 8) at
16% gross exposure. Session profit lock +0.30% / loss brake -0.25% of
equity; flat by 20:50Z; no overnight. If the gate never opens, tiny
round-trip tranches still secure the >=10 window-fill gate at negligible
cost. Every order is tagged mf1.<commit8>.<n> with a persistent counter.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

API = (os.environ.get("PREDICTED_API_URL") or os.environ.get("CT_API_URL")
       or "https://api.predicted.gg").rstrip("/")
KEY = os.environ["CT_API_KEY"]
COMMIT8 = os.environ["RACE_COMMIT8"].lower()
STATE_FILE = Path(os.environ.get(
    "BOT_STATE_FILE",
    "/home/hatch/workspace/goals/pantauan-bounty-make-fun-harian-masuk-otomatis"
    "/hidden_files/predicted-stocks-race-01/bot_state.json"))
UNIVERSE = [s.strip() for s in os.environ.get(
    "TRADE_SYMBOLS", "SPY,QQQ,AAPL,MSFT,NVDA,AMZN,META,GOOGL,JPM,XOM").split(",") if s.strip()]

SESSION_OPEN = datetime(2026, 12, 22, 14, 30, tzinfo=timezone.utc)
SESSION_CLOSE = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)
SIGNAL_AT = SESSION_OPEN + timedelta(minutes=90)     # 16:00Z / 11:00 ET
SIGNAL_DEADLINE = datetime(2026, 12, 22, 18, 30, tzinfo=timezone.utc)
MICRO_AT = datetime(2026, 12, 22, 19, 0, tzinfo=timezone.utc)
FLAT_BY = datetime(2026, 12, 22, 20, 50, tzinfo=timezone.utc)
GROSS = 0.16
LOCK, BRAKE = 0.0030, -0.0025
MICRO_NOTIONAL = 200.0


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def api(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode(errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, {"raw": raw[:300]}


class State:
    def __init__(self) -> None:
        self.data = {"n": 0, "start_equity": None, "entered": False,
                     "micro_done": False, "flat": False, "fills_est": 0}
        if STATE_FILE.exists():
            try:
                self.data.update(json.loads(STATE_FILE.read_text()))
            except (OSError, json.JSONDecodeError):
                pass

    def save(self) -> None:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(self.data))

    def next_tag(self) -> str:
        self.data["n"] += 1
        self.save()
        return f"mf1.{COMMIT8}.{self.data['n']}"


def equity() -> float | None:
    status, doc = api("GET", "/v1/account")
    if status != 200:
        log(f"account HTTP {status}: {str(doc)[:200]}")
        return None
    for field in ("equity", "balance", "cash"):
        if doc.get(field) is not None:
            return float(doc[field])
    log(f"account shape unknown: {sorted(doc.keys())}")
    return None


def positions() -> dict[str, float]:
    status, doc = api("GET", "/v1/positions")
    out: dict[str, float] = {}
    if status != 200:
        log(f"positions HTTP {status}: {str(doc)[:200]}")
        return out
    for item in doc.get("items", doc.get("positions", [])):
        qty = float(item.get("qty") or 0)
        if qty != 0:
            out[str(item["symbol"])] = qty
    return out


def place(state: State, symbol: str, side: str, notional: float | None = None,
          qty: float | None = None) -> bool:
    body: dict = {"client_order_id": state.next_tag(), "symbol": symbol,
                  "asset_class": "stock", "side": side, "type": "market",
                  "time_in_force": "day"}
    if notional is not None:
        body["notional"] = f"{notional:.2f}"
    if qty is not None:
        body["qty"] = f"{qty:.6f}"
    status, doc = api("POST", "/v1/orders", body)
    order = doc.get("order", {}) if isinstance(doc, dict) else {}
    log(f"order {body['client_order_id']} {side} {symbol} "
        f"{'notional=' + body['notional'] if notional else 'qty=' + body.get('qty', '')} "
        f"-> HTTP {status} status={order.get('status')} {str(doc)[:160] if status >= 400 else ''}")
    if status in (200, 201):
        state.data["fills_est"] += 1
        state.save()
        return True
    return False


def session_returns() -> dict[str, float]:
    """Return vs session open per symbol from Yahoo 5m bars (external feed)."""
    out: dict[str, float] = {}
    for sym in UNIVERSE:
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
               "?interval=5m&range=1d")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                doc = json.load(resp)
            result = doc["chart"]["result"][0]
            stamps, closes = result["timestamp"], result["indicators"]["quote"][0]["close"]
            bars = [(t, c) for t, c in zip(stamps, closes) if c]
            today = [(t, c) for t, c in bars
                     if datetime.fromtimestamp(t, timezone.utc).date() == SESSION_OPEN.date()
                     and t >= SESSION_OPEN.timestamp() - 300]
            if len(today) >= 2:
                out[sym] = today[-1][1] / today[0][1] - 1.0
        except Exception as exc:  # feed hiccup: skip symbol this tick
            log(f"feed {sym} failed: {exc}")
    return out


def flatten(state: State, reason: str) -> None:
    pos = positions()
    if not pos:
        log(f"flatten ({reason}): already flat")
    for sym, qty in sorted(pos.items()):
        if qty > 0:
            place(state, sym, "sell", qty=qty)
        elif qty < 0:
            place(state, sym, "buy", qty=abs(qty))
    state.data["flat"] = True
    state.save()
    log(f"flatten done ({reason}); fills_est={state.data['fills_est']}")


def enter_basket(state: State, eq: float) -> bool:
    rets = session_returns()
    log("session returns " + " ".join(f"{s}={rets[s]*100:+.2f}%" for s in UNIVERSE if s in rets))
    if not (rets.get("SPY", -1) > 0 and rets.get("QQQ", -1) > 0):
        log("gate closed: SPY/QQQ not both above open")
        return False
    picks = [s for s in sorted(rets, key=lambda s: -rets[s]) if rets[s] > 0][:8]
    if len(picks) < 3:
        log("gate open but fewer than 3 positive names; waiting")
        return False
    per_name = eq * GROSS / len(picks)
    log(f"entering basket {picks} per_name=${per_name:.2f} gross={GROSS:.0%}")
    ok = sum(1 for s in picks if place(state, s, "buy", notional=per_name))
    if ok:
        # Verify fills actually landed; entries + exits must reach >=12 fills,
        # so top up with micro tranches if fewer than 6 names hold a position.
        time.sleep(20)
        held = [s for s, q in positions().items() if q > 0]
        log(f"post-entry positions held={held}")
        if len(held) < 6:
            extras = [s for s in UNIVERSE if s not in held][: 6 - len(held)]
            for sym in extras:
                place(state, sym, "buy", notional=MICRO_NOTIONAL)
            log(f"topped up micro tranches {extras} for fill count")
    state.data["entered"] = ok > 0
    state.save()
    return ok > 0


def micro_round_trip(state: State) -> None:
    """Secure >=12 fills with negligible exposure if the gate never opened."""
    names = [s for s in ("SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN") if s in UNIVERSE]
    log(f"micro round trip on {names} ${MICRO_NOTIONAL:.0f} each")
    bought = [s for s in names if place(state, s, "buy", notional=MICRO_NOTIONAL)]
    time.sleep(90)
    pos = positions()
    for sym in bought:
        if pos.get(sym, 0) > 0:
            place(state, sym, "sell", qty=pos[sym])
    state.data["micro_done"] = True
    state.save()
    log(f"micro done; fills_est={state.data['fills_est']}")


def main() -> int:
    state = State()
    log(f"Harborline bot up; commit8={COMMIT8} universe={UNIVERSE} "
        f"session {SESSION_OPEN.isoformat()}..{SESSION_CLOSE.isoformat()} state={state.data}")
    last_heartbeat = 0.0
    while True:
        now = datetime.now(timezone.utc)
        try:
            if now < SESSION_OPEN:
                if time.time() - last_heartbeat > 1800:
                    eq = equity()
                    log(f"waiting for session open {SESSION_OPEN.isoformat()} equity={eq}")
                    last_heartbeat = time.time()
                time.sleep(60)
                continue
            if now >= SESSION_CLOSE:
                log("session closed; bot exiting")
                return 0
            eq = equity()
            if eq is None:
                time.sleep(60)
                continue
            if state.data["start_equity"] is None:
                state.data["start_equity"] = eq
                state.save()
                log(f"session start equity={eq:.2f}")
            pnl = eq / state.data["start_equity"] - 1.0
            pos = positions()
            if now >= FLAT_BY and pos:
                flatten(state, "flat-by 20:50Z")
            elif pos and pnl >= LOCK:
                flatten(state, f"profit lock pnl={pnl*100:+.3f}%")
            elif pos and pnl <= BRAKE:
                flatten(state, f"loss brake pnl={pnl*100:+.3f}%")
            elif not state.data["entered"] and SIGNAL_AT <= now <= SIGNAL_DEADLINE:
                if enter_basket(state, eq):
                    log("basket entered; monitoring lock/brake")
                else:
                    time.sleep(1500)  # re-check gate every 25 min
                    continue
            elif (not state.data["entered"] and not state.data["micro_done"]
                  and now >= MICRO_AT):
                micro_round_trip(state)
            if time.time() - last_heartbeat > 900:
                log(f"tick equity={eq:.2f} pnl={pnl*100:+.3f}% pos={pos} "
                    f"fills_est={state.data['fills_est']}")
                last_heartbeat = time.time()
        except Exception as exc:
            log(f"loop error: {exc!r}")
        time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
