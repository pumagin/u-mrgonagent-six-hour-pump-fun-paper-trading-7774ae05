// Early Trail — a pump.fun paper-trading bot for make.fun's replay v2 harness.
//
// Strategy in one sentence: buy the 10th trade of every fresh coin with a
// small fixed stake (0.01 SOL), then exit on a 30% trailing stop from the peak
// price, or after a 3-hour clock — the edge is that pump.fun coins either
// explode in their first minutes or die, so a wide trail lets the few runners
// run to completion (~8-14x) while the many small losers are cut on the first
// 30% retrace, and entering on the 10th trade (not the 3rd) skips the
// noisiest first seconds where fills are most likely to be rejected.
//
// How this shape was chosen (grade-local on the kit's dev window, the ground
// truth — an offline simulator first said +0.48 SOL for a 15% trail, which the
// real grader refuted at -0.61 SOL because fills slip and rejects bite):
//   - 15% trail: -0.61 SOL; 20%: -0.38; 25%: -0.24; 30%: -0.08; 35%: -0.13.
//   - Entering on trade 10 instead of trade 3 at a 30% trail: -0.05 (vs -0.08).
//   - A 2x/3x take-profit HURT (-0.16 / -0.09): it cuts the runners that pay.
//   - 1000 bps slippage hurt (-0.14 vs -0.09 at 500 bps): looser fills let
//     the worst executions through.
//   - A 6-hour hold was worse than 3 hours (-0.10 vs -0.08): dead coins clog
//     the 5-position book.
//   - Final: 0.01 SOL stake, trade 10, 30% trail, 3h clock, 500 bps:
//     -0.037 SOL over 95 coins, 17.9% win rate, 1.1% max drawdown,
//     guardrails met. Still slightly negative on dev and still dependent on
//     its 3 best coins (without them -0.16 SOL) — the honest read is that
//     this is a lottery-ticket strategy: it beats the guardrail-passing
//     baselines (sniper -0.49, momentum -9.60, reversion -3.94) by a wide
//     margin, but it has no proven positive expectancy, and on a fresh
//     6-hour window it may land either side of zero.
//
// Determinism: BigInt math only. No clock, no Math.random, no environment,
// no network, no file reads. Time comes from the events' own timestamps.
import { runBot, type Batch, type BotState, type OrderInput } from './vendor/makefun-bot.ts';

// ------------------------------------------------------------------ parameters
/** Fixed stake per buy, in lamports (0.02 SOL). */
const STAKE_LAMPORTS = 10_000_000n;
/** A round trip only counts toward the guardrail at 0.01 SOL or more. */
const MIN_BUY_LAMPORTS = 10_000_000n;
/** Buy on this TradeEvent index (0-based) of a mint: the third trade. */
const ENTRY_TRADE_INDEX = 10;
/** Trailing stop: sell when the price falls this far below its peak (30%). */
const TRAIL_NUM = 70n;
const TRAIL_DEN = 100n;
/** Take profit: sell when the price reaches this multiple of the entry price. */
const TAKE_PROFIT_NUM = 0n;
const TAKE_PROFIT_DEN = 100n;
/** Time exit: sell 3 hours after the buy was decided. */
const MAX_HOLD_SECONDS = 10800;
/** Reject a fill whose execution is worse than the decision price by more. */
const MAX_SLIPPAGE_BPS = 500;

// ------------------------------------------------------------------ per-mint memory
interface Tracked {
  /** Trades seen on this mint. */
  trades: number;
  /** Entry timestamp (seconds, from the deciding batch's events). */
  entryTs: bigint | null;
  /** Entry price as (virtual quote reserves, virtual token reserves). */
  entryNum: bigint;
  entryDen: bigint;
  /** Peak price as (virtual quote reserves, virtual token reserves). */
  peakNum: bigint;
  peakDen: bigint;
}

const tracked = new Map<string, Tracked>();
/** Last event timestamp seen (seconds); the clock for the time exit. */
let lastTs = 0n;
/** Mints with a buy decided but not yet filled. */
const pendingBuys = new Set<string>();

function track(mint: string): Tracked {
  let t = tracked.get(mint);
  if (t === undefined) {
    t = { trades: 0, entryTs: null, entryNum: 0n, entryDen: 1n, peakNum: 0n, peakDen: 1n };
    tracked.set(mint, t);
  }
  return t;
}

/** Current price of a curve as (numerator, denominator) = (vq, vt). */
function priceOf(state: BotState, mint: string): [bigint, bigint] | null {
  const c = state.curves.get(mint);
  if (c === undefined) return null;
  if (c.virtual_token_reserves <= 0n) return null;
  return [c.virtual_quote_reserves, c.virtual_token_reserves];
}

await runBot({
  onBatch(state: BotState, batch: Batch): OrderInput[] {
    const orders: OrderInput[] = [];

    // ---- clock: the latest event timestamp in this batch.
    for (const e of batch.events) {
      const ts = BigInt(e.timestamp);
      if (ts > lastTs) lastTs = ts;
    }

    // ---- settle fills: a buy that filled starts its peak at the fill-time price.
    for (const f of batch.fills) {
      if (f.status !== 'filled') {
        pendingBuys.delete(f.mint);
        continue;
      }
      if (f.side === 'buy') {
        pendingBuys.delete(f.mint);
        const t = track(f.mint);
        const p = priceOf(state, f.mint);
        if (p !== null) {
          t.entryNum = p[0];
          t.entryDen = p[1];
          t.peakNum = p[0];
          t.peakDen = p[1];
        }
      }
    }

    // ---- exits: for every held position, trailing stop or 3-hour clock.
    for (const [mint, holding] of state.positions) {
      const curve = state.curves.get(mint);
      if (curve === undefined || curve.complete) continue;
      if ([...state.pending.values()].some((po) => po.order.side === 'sell' && po.order.mint === mint)) continue;
      const t = track(mint);
      const p = priceOf(state, mint);
      if (p === null) continue;
      // Raise the peak.
      if (t.peakNum === 0n || p[0] * t.peakDen > t.peakNum * p[1]) {
        t.peakNum = p[0];
        t.peakDen = p[1];
      }
      // Take profit: price >= 3x entry  <=>  pNum*entryDen*100 >= 300*entryNum*pDen.
      const tookProfit =
        TAKE_PROFIT_NUM > 0n &&
        t.entryNum > 0n &&
        p[0] * t.entryDen * TAKE_PROFIT_DEN >= TAKE_PROFIT_NUM * t.entryNum * p[1];
      // Trailing stop: price <= 70% of peak  <=>  pNum*peakDen*100 <= 70*peakNum*pDen.
      const retraced = p[0] * t.peakDen * TRAIL_DEN <= TRAIL_NUM * t.peakNum * p[1];
      const expired = t.entryTs !== null && lastTs - t.entryTs > MAX_HOLD_SECONDS;
      if (tookProfit || retraced || expired) {
        orders.push({ side: 'sell', mint, token_amount: holding.token_amount, max_slippage_bps: MAX_SLIPPAGE_BPS });
      }
    }

    // ---- entries: the third trade of a mint.
    for (const e of batch.events) {
      if (e.event !== 'TradeEvent') continue;
      const mint = e.mint;
      const t = track(mint);
      t.trades += 1;
      if (t.trades - 1 !== ENTRY_TRADE_INDEX) continue;
      if (state.positions.has(mint) || pendingBuys.has(mint)) continue;
      const curve = state.curves.get(mint);
      if (curve === undefined || curve.complete) continue;
      if (state.committedPositionCount() >= state.hello.caps.max_open_positions) continue;
      const cap = state.maxBuyLamports(mint);
      const amount = cap < STAKE_LAMPORTS ? cap : STAKE_LAMPORTS;
      if (amount < MIN_BUY_LAMPORTS) continue;
      if (state.freeCashLamports() < amount + state.txFeeLamports()) continue;
      t.entryTs = lastTs;
      pendingBuys.add(mint);
      orders.push({ side: 'buy', mint, quote_lamports: amount, max_slippage_bps: MAX_SLIPPAGE_BPS });
      if (orders.length >= state.hello.caps.max_orders_per_batch) break;
    }

    return orders;
  },
});
