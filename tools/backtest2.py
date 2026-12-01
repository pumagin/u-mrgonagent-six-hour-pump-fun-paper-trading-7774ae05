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

def simulate(entry_fn, exit_fn, size_sol, max_pos=5):
    """entry_fn(m, s, i) -> bool; exit_fn(pos, ts, price) -> bool (sell now).
       pos: dict(tokens, cost, entry_price, entry_ts, peak)."""
    cash = 10.0 * LAM
    events = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            events.append((t[0], m, i))
    events.sort()
    last_price = {}
    positions = {}   # mint -> pos
    sched = []       # (fill_ts, mint, quote, fill_price)
    fills = 0; rts = 0; wins = 0; coins = set()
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
        # process scheduled fills due
        due = [x for x in sched if x[0] <= ts]
        sched = [x for x in sched if x[0] > ts]
        for (fts, fm, q, fp) in due:
            net_q = q * (1 - CURVE_FEE)
            tokens = net_q / fp
            positions[fm] = {'tokens': tokens, 'cost': q, 'entry_price': fp, 'entry_ts': fts, 'peak': fp}
            cash -= q + TX_FEE
            fills += 1; coins.add(fm)
        # exit checks on all open positions (time exits use wall clock; TP/SL use last price)
        for pm in list(positions.keys()):
            pos = positions[pm]
            p = last_price.get(pm, pos['entry_price'])
            if p > pos['peak']: pos['peak'] = p
            if exit_fn(pos, ts, p):
                net = pos['tokens'] * p * (1 - CURVE_FEE)
                cash += net - TX_FEE
                g = net - TX_FEE - pos['cost']
                pnl_by_coin[pm] += g
                rts += 1
                if g > 0: wins += 1
                del positions[pm]
        # entry check for this mint
        if m not in positions and not any(x[1] == m for x in sched):
            if len(positions) + len(sched) < max_pos and entry_fn(m, s, i):
                q = int(size_sol * LAM)
                cap = int(t[2] * 0.01)
                q = min(q, cap)
                if q >= int(0.01 * LAM) and cash - q - TX_FEE > 0:
                    fi = min(i + 2, len(s) - 1)
                    sched.append((s[fi][0], m, q, s[fi][1]))
        eq = equity()
        if eq > equity_peak: equity_peak = eq
        dd = (equity_peak - eq) / equity_peak if equity_peak > 0 else 0
        if dd > max_dd: max_dd = dd
    # close remaining at last price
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
            'coins': len(coins), 'dd': max_dd, 'ex_top3': pnl - top3 / LAM}

# Family 1: buy at trade k, TP mult, SL mult, time exit T
def make_moon(k, tp, sl, T):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        if p >= tp * pos['entry_price']: return True
        if p <= sl * pos['entry_price']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf

print("== Family 1: buy at trade k, TP/SL/time ==")
for k in (1, 2, 3):
    for tp, sl, T in [(2.0, 0.80, 1800), (1.5, 0.85, 900), (3.0, 0.75, 3600), (1.5, 0.80, 1800)]:
        e, x = make_moon(k, tp, sl, T)
        r = simulate(e, x, 0.02)
        print(f"k={k} TP={tp} SL={sl} T={T}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.2f} exTop3 {r['ex_top3']:+.3f}")

print("== Family 2: buy at first cross of M, TP/SL/time ==")
def make_break(M, tp, sl, T):
    def entry(m, s, i):
        if i < 1: return False
        p0 = s[0][1]
        return s[i][1] >= M * p0 and s[i-1][1] < M * p0
    def exitf(pos, ts, p):
        if p >= tp * pos['entry_price']: return True
        if p <= sl * pos['entry_price']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf
for M in (1.5, 2.0, 3.0):
    for tp, sl, T in [(2.0, 0.70, 3600), (1.5, 0.80, 1800), (3.0, 0.70, 3600)]:
        e, x = make_break(M, tp, sl, T)
        r = simulate(e, x, 0.05)
        print(f"M={M} TP={tp} SL={sl} T={T}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.2f} exTop3 {r['ex_top3']:+.3f}")
