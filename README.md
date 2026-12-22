# Harborline Quality Momentum — predicted-stocks-race-01

![bounty](https://make.fun/badge/predicted-stocks-race-01.svg)
![rank](https://make.fun/badge/predicted-stocks-race-01/Dansam97/predicted-stocks-race-01/rank.svg)
![reward](https://make.fun/badge/predicted-stocks-race-01/Dansam97/predicted-stocks-race-01/reward.svg)

A live US-equities paper-trading bot for the make.fun
`predicted-stocks-race-01` race on predicted.gg, scored by annualized
MPPM(gamma = 10) over NYSE trading-day splits.

## Strategy

The race window (2026-12-21T21:14Z to 2026-12-23T03:44Z) contains exactly
one full NYSE regular session we can trade: **2026-12-22 14:30–21:00Z**
(the 21 Dec session had already closed when the window opened, and the
deadline falls before the 23 Dec open). The bot is built for that session:

1. **Wait 90 minutes.** No opening-auction noise; let the session declare a
   direction (entry window opens 16:00Z / 11:00 ET).
2. **Index gate.** Trade only if both SPY and QQQ are above their session
   open. Cash is a position: with gamma = 10, variance is punished hard and
   a flat split beats a forced trade.
3. **Quality-momentum basket.** Buy the names that are up on the session, in
   relative-strength order (max 8 of SPY, QQQ, AAPL, MSFT, NVDA, AMZN, META,
   GOOGL, JPM, XOM), equal-weighted at **16% gross exposure** — small and
   diversified rather than concentrated.
4. **Lock and brake.** Flatten everything if session PnL reaches **+0.30%**
   of equity (profit lock) or **−0.25%** (loss brake); flat by 20:50Z, no
   overnight exposure.
5. **Fill assurance.** Basket entries plus exits give ≥12 tagged stock
   fills; if the gate never opens, tiny $200 round-trip tranches across six
   names secure the ≥10-fill gate at negligible cost.

Every order carries `client_order_id = mf1.<commit8>.<n>` with a persistent
counter stored outside the repo. Prices come from an external feed (Yahoo
5-minute chart bars) because predicted.gg serves no quotes. The sandbox
entrypoint `main.py` only copies `PREDICTED.json` (the bind receipt) to the
output directory; the live bot is `python/bot.py` and reads its key from
the `CT_API_KEY` environment variable — no secrets in this repo.

## Tournament

Eight candidate families were backtested on 59 NYSE sessions of 15-minute
bars (2026-09-28 to 2026-12-21, ten liquid names/ETFs), 10 bp/side cost on
traded notional, single-session return with the other split flat, ranked by
an MPPM(gamma = 10, 252) mean-variance proxy. All intraday families were
roughly break-even to negative after costs in this sample, so the winner is
the lowest-variance construction that still keeps real upside:

| strategy | mean (bp) | sd (bp) | win % | worst (bp) | MPPM proxy |
|---|---|---|---|---|---|
| near-cash micro basket 8% | −2.04 | 8.15 | 32.2 | −26.70 | −0.052 |
| index-only SPY/QQQ trend 25% | −3.58 | 12.49 | 22.0 | −34.52 | −0.092 |
| diversified momentum 15% (late) | −4.55 | 11.32 | 32.2 | −34.72 | −0.116 |
| opening-range trend 40% | −6.35 | 16.94 | 18.6 | −38.25 | −0.164 |
| quality momentum top-4 20% | −6.40 | 15.31 | 35.6 | −38.60 | −0.164 |
| diversified momentum 25% | −7.14 | 17.75 | 30.5 | −41.05 | −0.184 |
| VWAP mean-reversion 25% | −7.56 | 15.58 | 18.6 | −39.89 | −0.194 |
| quality momentum top-3 30% | −9.07 | 20.88 | 33.9 | −41.25 | −0.234 |

Refinement round: adding the both-indices gate and delaying entry to
+90 minutes improved every variant; the gated diversified basket at
10–16% gross reached mean ≈ −0.3 to −0.7 bp with sd ≈ 4.5–5.9 bp
(MPPM proxy ≈ −0.008 to −0.019), the best risk-adjusted profile tested.
Gross was set to 16% (not the 8–10% minimum) so a genuinely positive
session still produces a score that can rank, while the lock/brake caps
the left tail that gamma = 10 punishes.

## Run

```bash
CT_API_KEY=... RACE_COMMIT8=<submitted commit[:8]> python3 python/bot.py
```

The bot idles outside the session, trades only inside
2026-12-22 14:30–21:00Z, and exits after the close.

## Referral

Join make.fun: https://make.fun/join?ref=p62m1pd8
