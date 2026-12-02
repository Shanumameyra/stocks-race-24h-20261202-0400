# Build notes — stocks-race-24h-20261202-0400 (batch 19, bounty #11)

- Account: @rapid-pika-70 only, wallet 8QhbYm7kNGpZ2FsrtVL1unDtK2KE7pcKcfXRfnZKu4jr
- Bounty: $100, deadline 3 Des 2026 11:00 WIB (2026-12-03T04:00:00Z)
- opensAt (API verified): 2026-12-02T04:00:00Z; entryFeeUsd: null (FREE); status: open
- Builder session started: 2 Des 2026 07:27 UTC (14:27 WIB) — after opensAt
- Repo: https://github.com/Shanumameyra/stocks-race-24h-20261202-0400
- Kit: kit.tar.gz (bundle sha256 398b8baac57b11c229edaf2425e4b630b77c45cc21244e09edbd2543f8dced1f), extracted to kit/
- Dev window: 1,440 1-min bars, 1 Des 04:01 UTC -> 2 Des 04:00 UTC

## Backtest (backtest.py, exact fill model; validated: buy-and-hold reproduces
## the grader exactly at +$1.96 / 4 trades / maxDD 1.48%)

| strategy | net PnL | trades | maxDD |
|---|---|---|---|
| buy-and-hold 4-way | +$1.96 | 4 | 1.48% |
| momentum top3 /24 bars | -$35.60 | 75 | 3.69% |
| ema-cross 8/21 50% | -$86.69 | 96 | 8.62% |
| ema 120/360 50% | +$5.21 | 6 | 0.74% |
| pullback tp=60 | -$82.05 | 202 | 8.21% |
| breakout look=60 | -$38.31 | 102 | 3.83% |
| slow-rot look=240 per=60 | -$21.29 | 21 | 2.56% |
| rebalance tilt=1.0 per=60 look=120 | +$2.02 | 41 | 1.47% |
| rebalance tilt=1.5 per=60 look=120 | +$1.82 | 59 | 1.48% |
| rebalance tilt=2.0 per=60 look=120 | +$1.78 | 66 | 1.49% |
| top2-heavy 40/40/10/10 | -$9.18 | 45 | 2.38% |
| risk-off overlays | unstable (-$2.02..+$2.30) | — | — |

## Chosen strategy
Tilt-rebalance: equal $250 buys at bar 0, hourly rebalance to 25% + 1.5x
(trailing 120-bar return minus mean), floor 5%, legs > $2 only.
Backtest: +$1.82, 59 trades, maxDD 1.48%. Chosen over tilt=1.0 (+$2.02, 41
trades) for the larger trade-count margin above the 20-trade guardrail.
Risk-off overlay rejected: unstable across thresholds (overfit).

## Grade-local result (official kit harness, --driver process)
- status finished, valid true, error none, 0 rejected orders
- net PnL **+$1.826845**, trades **60**, max drawdown **1.483%**, fees $2.310164, Sharpe 0.00394
- Matches the Python backtest (+$1.82, 59 trades) to the cent; passes dev gate (PnL > 0)
  and the 20-trade guardrail with a wide margin.

## Repo checklist
- [ ] README with 3 live make.fun badges
- [ ] GitHub About: homepage https://make.fun/bounty/stocks-race-24h-20261202-0400 + topic `makefun`
- [ ] LICENSE contains SPDX-License-Identifier: MIT
- [ ] .makefun/owner.json = {"wallet":"8QhbYm7kNGpZ2FsrtVL1unDtK2KE7pcKcfXRfnZKu4jr"}
- [ ] main.ts written fresh in 2+ write/edit calls; vendor SDK byte-identical (sha256 9677370b0ab7e759c486a929afc95a11fb0fb32c7ec37053d3ebabd426aec5c8)
- [ ] No `makefun login` run; no keypair touched
