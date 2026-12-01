#!/bin/bash
# Sweep strategy configs through grade-local (ground truth).
# grade-local grades the bot's HEAD commit, so each config is committed.
KIT=~/workspace/make-fun/pumpfun-01/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05-kit
BOT=~/workspace/make-fun/pumpfun-v2
cd "$KIT"
run() {
  local tag="$1" entry="$2" trail_num="$3" trail_den="$4" thold="$5"
  sed -i -E "s/^const ENTRY_TRADE_INDEX = .*/const ENTRY_TRADE_INDEX = $entry;/" "$BOT/main.ts"
  sed -i -E "s/^const TRAIL_NUM = .*/const TRAIL_NUM = ${trail_num}n;/" "$BOT/main.ts"
  sed -i -E "s/^const TRAIL_DEN = .*/const TRAIL_DEN = ${trail_den}n;/" "$BOT/main.ts"
  sed -i -E "s/^const MAX_HOLD_SECONDS = .*/const MAX_HOLD_SECONDS = $thold;/" "$BOT/main.ts"
  (cd "$BOT" && git commit -qam "sweep: $tag")
  local out
  out=$(node cli/makefun.mjs grade-local --kit . --bot "$BOT" --driver process 2>/dev/null)
  local pnl=$(echo "$out" | grep -E '^net PnL' | awk '{print $3}')
  local tr=$(echo "$out" | grep -E '^trading' | sed 's/^trading *//')
  local top=$(echo "$out" | grep -E '^top coins' | sed 's/^top coins *//')
  local gd=$(echo "$out" | grep -E '^guardrails' | sed 's/^guardrails *//')
  echo "[$tag] PnL=$pnl SOL | $tr | top: $top | $gd"
}
run "k2-trail0.20-T3h" 2 80 100 10800
run "k2-trail0.25-T3h" 2 75 100 10800
run "k2-trail0.30-T3h" 2 70 100 10800
run "k2-trail0.35-T3h" 2 65 100 10800
run "k2-trail0.30-T6h" 2 70 100 21600
run "k10-trail0.30-T3h" 10 70 100 10800
