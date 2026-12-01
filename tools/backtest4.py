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
T0 = min(s[0][0] for s in SERIES.values())
T1 = max(s[-1][0] for s in SERIES.values())
MID = (T0 + T1) // 2

def simulate(entry_fn, exit_fn, size_sol, max_pos=5, t_start=None, t_end=None):
    cash = 10.0 * LAM
    events = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            if t_start and t[0] < t_start: continue
            if t_end and t[0] > t_end: continue
            events.append((t[0], m, i))
    events.sort()
    last_price = {}
    positions = {}
    sched = []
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
        due = [x for x in sched if x[0] <= ts]
        sched = [x for x in sched if x[0] > ts]
        for (fts, fm, q, fp) in due:
            net_q = q * (1 - CURVE_FEE)
            tokens = net_q / fp
            positions[fm] = {'tokens': tokens, 'cost': q, 'entry_price': fp, 'entry_ts': fts, 'peak': fp}
            cash -= q + TX_FEE
            fills += 1; coins.add(fm)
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

def make_trail(k, trail, T):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        if p <= (1 - trail) * pos['peak']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf

print("== Trailing-stop sweep (full window) ==")
for k in (2,):
    for trail in (0.10, 0.12, 0.15, 0.18, 0.20, 0.25):
        for T in (6*3600, 3*3600):
            for sz in (0.01, 0.02, 0.03):
                e, x = make_trail(k, trail, T)
                r = simulate(e, x, sz)
                print(f"k={k} trail={trail} T={T//3600}h sz={sz}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f}")

print("== Split-half check for best configs ==")
for (k, trail, T, sz) in [(2, 0.15, 6*3600, 0.01), (2, 0.15, 6*3600, 0.02), (2, 0.12, 6*3600, 0.02), (2, 0.10, 6*3600, 0.02), (2, 0.15, 3*3600, 0.02)]:
    e, x = make_trail(k, trail, T)
    r1 = simulate(e, x, sz, t_start=T0, t_end=MID)
    r2 = simulate(e, x, sz, t_start=MID, t_end=T1)
    print(f"k={k} trail={trail} T={T//3600}h sz={sz}: first-half PnL {r1['pnl']:+.3f} (coins {r1['coins']}) | second-half PnL {r2['pnl']:+.3f} (coins {r2['coins']})")
