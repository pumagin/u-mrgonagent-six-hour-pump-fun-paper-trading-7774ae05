import gzip, json, glob
from collections import defaultdict

def load():
    series = defaultdict(list)
    for f in sorted(glob.glob('/home/hatch/workspace/make-fun/pumpfun-01/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05-kit/dataset/events/*.gz')):
        with gzip.open(f,'rt') as fh:
            for line in fh:
                e = json.loads(line)
                if e['event'] == 'TradeEvent':
                    p = int(e['virtual_sol_reserves']) / int(e['virtual_token_reserves'])
                    series[e['mint']].append((int(e['timestamp']), p, int(e['real_sol_reserves'])))
    return series
SERIES = load()
LAM = 1_000_000_000
CURVE_FEE = 0.0125
TX_FEE = 105_000
SLIP = 0.05  # 500 bps max slippage

def simulate(entry_fn, exit_fn, size_sol, max_pos=5):
    """exit_fn(pos, ts, price) -> bool. Fills model 2-trade latency + 5% slippage.
       Buys rejected on slippage are dropped; sells rejected are retried next trade."""
    cash = 10.0 * LAM
    events = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            events.append((t[0], m, i))
    events.sort()
    last_price = {}
    positions = {}
    # pending: dict mint -> (kind, fill_idx, amount_or_tokens, dec_price, quote)
    pending = {}
    fills = 0; rts = 0; wins = 0; coins = set(); rejected = 0
    pnl_by_coin = defaultdict(float)
    equity_peak = cash; max_dd = 0.0
    def equity():
        eq = cash
        for m, pos in positions.items():
            eq += pos['tokens'] * last_price.get(m, pos['entry_price']) * (1 - CURVE_FEE)
        return eq
    for (ts, m, i) in events:
        s = SERIES[m]
        t = s[i]
        last_price[m] = t[1]
        # attempt pending fill for this mint
        if m in pending:
            kind, fi, amt, dec_p, quote = pending[m]
            if i >= fi:
                p = t[1]
                if kind == 'buy':
                    if p > dec_p / (1 - SLIP):  # tokens >5% worse -> rejected
                        rejected += 1
                        del pending[m]
                    else:
                        net_q = quote * (1 - CURVE_FEE)
                        tokens = net_q / p
                        positions[m] = {'tokens': tokens, 'cost': quote, 'entry_price': p, 'entry_ts': ts, 'peak': p}
                        cash -= quote + TX_FEE
                        fills += 1; coins.add(m)
                        del pending[m]
                else:  # sell
                    if p < dec_p * (1 - SLIP):
                        rejected += 1
                        # retry next trade
                        pending[m] = ('sell', i + 1, amt, p, quote)
                    else:
                        pos = positions[m]
                        net = amt * p * (1 - CURVE_FEE)
                        cash += net - TX_FEE
                        g = net - TX_FEE - pos['cost']
                        pnl_by_coin[m] += g
                        rts += 1
                        if g > 0: wins += 1
                        del positions[m]
                        del pending[m]
        # exit checks on all open positions (no pending sell)
        for pm in list(positions.keys()):
            if pm in pending: continue
            pos = positions[pm]
            p = last_price.get(pm, pos['entry_price'])
            if p > pos['peak']: pos['peak'] = p
            if exit_fn(pos, ts, p):
                pending[pm] = ('sell', 10**18, pos['tokens'], p, 0)  # decide now; fill idx set below
                # fill target = next trade index of that mint: find via series
                # approximate: fill at next trade after current global event -> use pm's next index
                # we store desired fill as (current idx of pm + 2); compute from last seen index
                pending[pm] = ('sell', pos.get('_idx', 0) + 2, pos['tokens'], p, 0)
        # entry check for this mint
        if m not in positions and m not in pending:
            if len(positions) + len([1 for k in pending if pending[k][0]=='buy']) < max_pos and entry_fn(m, s, i):
                q = int(size_sol * LAM)
                cap = int(t[2] * 0.01)
                q = min(q, cap)
                if q >= int(0.01 * LAM) and cash - q - TX_FEE > 0:
                    pending[m] = ('buy', i + 2, 0, t[1], q)
        # track per-mint last index for sell fill targeting
        for pm in list(positions.keys()):
            if pm == m:
                positions[pm]['_idx'] = i
        eq = equity()
        if eq > equity_peak: equity_peak = eq
        dd = (equity_peak - eq) / equity_peak if equity_peak > 0 else 0
        if dd > max_dd: max_dd = dd
    for pm, pos in list(positions.items()):
        p = last_price.get(pm, pos['entry_price'])
        net = pos['tokens'] * p * (1 - CURVE_FEE)
        cash += net - TX_FEE
        g = net - TX_FEE - pos['cost']
        pnl_by_coin[pm] += g
        rts += 1
        if g > 0: wins += 1
    pnl = cash / LAM - 10.0
    gains = sorted(pnl_by_coin.values(), reverse=True)
    top3 = sum(g for g in gains[:3] if g > 0)
    return {'pnl': pnl, 'fills': fills, 'rts': rts, 'win': wins/rts if rts else 0,
            'coins': len(coins), 'dd': max_dd, 'ex_top3': pnl - top3 / LAM, 'rej': rejected}

def make(k, trail, tp, T):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        if tp and p >= tp * pos['entry_price']: return True
        if p <= (1 - trail) * pos['peak']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf

print("== Realistic execution: trail x TP, k=2, sz=0.02, T=3h ==")
for trail in (0.10, 0.12, 0.15, 0.20):
    for tp in (None, 1.5, 2.0):
        e, x = make(2, trail, tp, 3*3600)
        r = simulate(e, x, 0.02)
        print(f"trail={trail} TP={tp}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== T=6h ==")
for trail in (0.12, 0.15):
    for tp in (None, 2.0):
        e, x = make(2, trail, tp, 6*3600)
        r = simulate(e, x, 0.02)
        print(f"trail={trail} TP={tp}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")

print("== DEBUG ==")
import collections
# count entry attempts, cap blocks, slippage rejects for trail 0.15
def debug_sim():
    entry_attempts = 0; cap_block = 0; cash_block = 0; buy_decided = 0
    # monkeypatch by re-running simulate with prints is messy; replicate entry logic quickly
    for m, s in SERIES.items():
        if len(s) > 2:
            entry_attempts += 1
            cap = int(s[2][2] * 0.01)
            q = min(int(0.02 * LAM), cap)
            if q < int(0.01 * LAM):
                cap_block += 1
    print(f"coins with >=3 trades: {entry_attempts}, cap-blocked at i=2: {cap_block}")
    # price move from trade 2 to trade 4
    moves = []
    for m, s in SERIES.items():
        if len(s) > 4:
            moves.append(s[4][1] / s[2][1])
    moves.sort()
    n = len(moves)
    print(f"price trade4/trade2: p50 {moves[n//2]:.3f} p75 {moves[int(n*0.75)]:.3f} frac >1.0526: {sum(1 for x in moves if x>1.0526)/n:.3f}")
debug_sim()
