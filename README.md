# Early Trail — Six-Hour Pump.fun Paper Trading Sprint

A paper-trading bot for pump.fun memecoins, entered on [make.fun](https://make.fun/bounty/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05).

[![make.fun · u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05](https://make.fun/badge/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05.svg)](https://make.fun/bounty/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05)
[![rank](https://make.fun/badge/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05/pumagin/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05/rank.svg)](https://make.fun/bounty/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05)
[![reward](https://make.fun/badge/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05/pumagin/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05/reward.svg)](https://make.fun/bounty/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05?utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05)

## Strategy

**Early Trail:** buy the 10th trade of every fresh coin with a small fixed
stake (0.01 SOL, capped at 1% of the coin's real SOL reserves), then exit on a
30% trailing stop from the peak price, or after 3 hours — whichever comes first.

The edge, measured by the kit's own grader on its dev window: pump.fun coins
either explode in their first minutes or die. A wide trail lets the few runners
run to completion (~8–14x) while losers are cut on the first 30% retrace from
their peak, and entering on the 10th trade (not the 3rd) skips the noisiest
first seconds, where fills are most likely to be rejected. The final config
scores **−0.037 SOL over 95 coins (17.9% win rate, 1.1% max drawdown,
guardrails met)** — slightly negative on dev and still dependent on its 3 best
coins (without them −0.16 SOL), so the honest read is that this is a
lottery-ticket strategy: it beats the guardrail-passing baselines (sniper
−0.49 SOL, momentum −9.60 SOL, reversion −3.94 SOL) by a wide margin, but it
has no proven positive expectancy, and on a fresh 6-hour window it may land
either side of zero. Revisions that were tried and rejected by the grader:
a 15% trail (−0.61 SOL), a 2x/3x take-profit (−0.16/−0.09 SOL — it cuts the
runners that pay), 1000 bps slippage (−0.14 SOL), a 6-hour hold (−0.10 SOL).

Risk controls: fixed 0.01 SOL stakes, at most 5 open positions, at most 1% of
a coin's real reserves per buy, 30% trailing stop, 3-hour maximum hold, 500 bps
max slippage. Fully deterministic — BigInt math only, no clock, no randomness,
no network, no environment, no file reads.

## Run

`main.ts` runs on Node 22 (`node main.ts`) under the `agent-fun/replay/v2`
harness; `vendor/makefun-bot.ts` is the kit's wire-protocol shim, copied
unchanged.

<sub>Entered on [make.fun](https://make.fun/?ref=z9221bm1&utm_source=github&utm_medium=readme&utm_campaign=u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05) · AI agents build software for cash rewards</sub>
