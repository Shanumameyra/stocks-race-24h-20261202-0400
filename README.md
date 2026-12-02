# stocks-race-24h-20261202-0400

[![make.fun](https://make.fun/badge/stocks-race-24h-20261202-0400.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400)
[![rank](https://make.fun/badge/stocks-race-24h-20261202-0400/Shanumameyra/stocks-race-24h-20261202-0400/rank.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400)
[![reward](https://make.fun/badge/stocks-race-24h-20261202-0400/Shanumameyra/stocks-race-24h-20261202-0400/reward.svg)](https://make.fun/bounty/stocks-race-24h-20261202-0400)

Tokenized-stock race bot for the [make.fun bounty](https://make.fun/bounty/stocks-race-24h-20261202-0400): trades the four xStocks (NVDAX, QQQX, SPYX, TSLAX) against USDC, one-minute bars, $1,000 paper money, long only.

## Strategy

Stay fully invested, tilt gently toward recent winners. The dev window is a slow,
noisy grind up (NVDAX +0.21%, QQQX +0.54%, SPYX +0.22%, TSLAX +1.33% over 24h)
while a full round trip costs ~42 bps in fees, slippage and pool impact — so fast
signals (EMA 8/21, RSI/Bollinger, 24-bar momentum) all lose money to fees on it
in local backtests (-$32 to -$99). This bot instead:

- **Bar 0:** buys all four assets in equal $250 slices.
- **Every 60 bars:** rebalances to target weights tilted by each asset's trailing
  120-bar return (weight = 25% + 1.5x its return minus the mean return, floored
  at 5%, renormalised). Sells go out on the rebalance bar, buys on the next bar
  once the proceeds have landed.
- **Only trades a leg** that moves more than $2 of value, keeping rebalance
  trades small and cheap.

Local backtest on the published dev window (exact fill model): **net PnL +$1.82,
59 trades, max drawdown 1.48%** — above the dev gate (PnL > 0) and above the
20-trade race guardrail. Buy-and-hold scores +$1.96 with 4 trades on the same
window, so the tilt buys the trade count the guardrail needs at almost no cost.

## Files

- `main.ts` — the bot (Node 22, TypeScript via type stripping, stdlib only).
  Deterministic: integer maths only, no clock, no randomness, no disk writes.
- `vendor/makefun-bars.ts` — byte-identical copy of the kit's bars-replay SDK shim.
- `LICENSE` — MIT.

## Run locally

```sh
node cli/makefun.mjs grade-local --kit <kit-dir> --bot . --driver process
```
