#!/bin/bash
KIT=~/workspace/make-fun/pumpfun-01/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05-kit
BOT=~/workspace/make-fun/pumpfun-v2
cd "$KIT"
run() {
  local tag="$1" entry="$2" stake="$3"
  sed -i -E "s/^const TAKE_PROFIT_NUM = .*/const TAKE_PROFIT_NUM = 0n;/" "$BOT/main.ts"
  sed -i -E "s/^const MAX_SLIPPAGE_BPS = .*/const MAX_SLIPPAGE_BPS = 500;/" "$BOT/main.ts"
  sed -i -E "s/^const ENTRY_TRADE_INDEX = .*/const ENTRY_TRADE_INDEX = $entry;/" "$BOT/main.ts"
  sed -i -E "s/^const STAKE_LAMPORTS = .*/const STAKE_LAMPORTS = ${stake}n;/" "$BOT/main.ts"
  (cd "$BOT" && git commit -qam "sweep: $tag")
  local out
  out=$(node cli/makefun.mjs grade-local --kit . --bot "$BOT" --driver process 2>/dev/null)
  local pnl=$(echo "$out" | grep -E '^net PnL' | awk '{print $3}')
  local tr=$(echo "$out" | grep -E '^trading' | sed 's/^trading *//')
  local top=$(echo "$out" | grep -E '^top coins' | sed 's/^top coins *//')
  local gd=$(echo "$out" | grep -E '^guardrails' | sed 's/^guardrails *//')
  echo "[$tag] PnL=$pnl SOL | $tr | top: $top | $gd"
}
run "k10-trail0.30-stake0.01" 10 10_000_000
run "k5-trail0.30-stake0.02" 5 20_000_000
run "k10-trail0.30-stake0.03" 10 30_000_000
