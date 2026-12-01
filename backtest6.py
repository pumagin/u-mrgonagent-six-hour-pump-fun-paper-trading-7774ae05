import gzip, json, glob, bisect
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
LATENCY_S = 1  # ~2 slots

# per-mint time-sorted price lookup
TS = {}; PR = {}
for m, s in SERIES.items():
    TS[m] = [t[0] for t in s]
    PR[m] = [t[1] for t in s]
def price_at(m, ts):
    ts_list = TS[m]
    i = bisect.bisect_right(ts_list, ts) - 1
    if i < 0: return PR[m][0]
    return PR[m][i]

def simulate(entry_fn, exit_fn, size_sol, slip_bps, max_pos=5):
    slip = slip_bps / 10000.0
    cash = 10.0 * LAM
    events = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            events.append((t[0], m, i))
    events.sort()
    last_price = {}
    positions = {}
    # pending fills: list of (fill_ts, kind, mint, amount, dec_price, quote)
    pending = []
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
        # process due fills (by time)
        due, pending = [x for x in pending if x[0] <= ts], [x for x in pending if x[0] > ts]
        for (fts, kind, fm, amt, dec_p, quote) in due:
            p = price_at(fm, fts)
            if kind == 'buy':
                if p > dec_p / (1 - slip):
                    rejected += 1
                else:
                    net_q = quote * (1 - CURVE_FEE)
                    tokens = net_q / p
                    positions[fm] = {'tokens': tokens, 'cost': quote, 'entry_price': p, 'entry_ts': fts, 'peak': p}
                    cash -= quote + TX_FEE
                    fills += 1; coins.add(fm)
            else:
                if p < dec_p * (1 - slip):
                    rejected += 1
                    # retry: re-decide now at current price (like the real bot re-sending each batch)
                    pending.append((ts + LATENCY_S, 'sell', fm, amt, p, 0))
                else:
                    pos = positions[fm]
                    net = amt * p * (1 - CURVE_FEE)
                    cash += net - TX_FEE
                    g = net - TX_FEE - pos['cost']
                    pnl_by_coin[fm] += g
                    rts += 1
                    if g > 0: wins += 1
                    del positions[fm]
        # exit checks
        for pm in list(positions.keys()):
            if any(x[2] == pm and x[1] == 'sell' for x in pending): continue
            pos = positions[pm]
            p = last_price.get(pm, pos['entry_price'])
            if p > pos['peak']: pos['peak'] = p
            if exit_fn(pos, ts, p):
                pending.append((ts + LATENCY_S, 'sell', pm, pos['tokens'], p, 0))
        # entry check
        if m not in positions and not any(x[2] == m for x in pending):
            nbuy = sum(1 for x in pending if x[1] == 'buy')
            if len(positions) + nbuy < max_pos and entry_fn(m, s, i):
                q = int(size_sol * LAM)
                cap = int(t[2] * 0.01)
                q = min(q, cap)
                if q >= int(0.01 * LAM) and cash - q - TX_FEE > 0:
                    pending.append((ts + LATENCY_S, 'buy', m, 0, t[1], q))
        eq = equity()
        if eq > equity_peak: equity_peak = eq
        dd = (equity_peak - eq) / equity_peak if equity_peak > 0 else 0
        if dd > max_dd: max_dd = dd
    # end of data: fill remaining pending at last price, close positions
    for (fts, kind, fm, amt, dec_p, quote) in pending:
        p = last_price.get(fm, dec_p)
        if kind == 'buy':
            if p <= dec_p / (1 - slip):
                net_q = quote * (1 - CURVE_FEE)
                positions[fm] = {'tokens': net_q / p, 'cost': quote, 'entry_price': p, 'entry_ts': fts, 'peak': p}
                cash -= quote + TX_FEE
                fills += 1; coins.add(fm)
        else:
            pos = positions.get(fm)
            if pos:
                net = amt * p * (1 - CURVE_FEE)
                cash += net - TX_FEE
                g = net - TX_FEE - pos['cost']
                pnl_by_coin[fm] += g
                rts += 1
                if g > 0: wins += 1
                del positions[fm]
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

print("== Time-based fills: trail 0.15, T=3h, sz=0.02, slippage sweep ==")
for slip in (500, 1000, 2000, 5000):
    e, x = make(2, 0.15, None, 3*3600)
    r = simulate(e, x, 0.02, slip)
    print(f"slip={slip}bps: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== trail sweep at slip=2000 ==")
for trail in (0.10, 0.12, 0.15, 0.20, 0.25):
    e, x = make(2, trail, None, 3*3600)
    r = simulate(e, x, 0.02, 2000)
    print(f"trail={trail}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== TP sweep at slip=2000, trail=0.15 ==")
for tp in (None, 1.5, 2.0, 3.0):
    e, x = make(2, 0.15, tp, 3*3600)
    r = simulate(e, x, 0.02, 2000)
    print(f"TP={tp}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")

print("== Wide trail sweep, slip=500 ==")
for trail in (0.25, 0.30, 0.35, 0.40, 0.50):
    for T in (3*3600, 6*3600, 12*3600):
        e, x = make(2, trail, None, T)
        r = simulate(e, x, 0.02, 500)
        print(f"trail={trail} T={T//3600}h: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== k sweep at trail=0.30, T=6h, slip=500 ==")
for k in (0, 1, 2, 3, 5, 10):
    e, x = make(k, 0.30, None, 6*3600)
    r = simulate(e, x, 0.02, 500)
    print(f"k={k}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== TP sweep at trail=0.30, T=6h, slip=500 ==")
for tp in (None, 1.5, 2.0, 3.0):
    e, x = make(2, 0.30, tp, 6*3600)
    r = simulate(e, x, 0.02, 500)
    print(f"TP={tp}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")

print("== Pure time exit (no price exits), slip=500 ==")
def make_time(k, T):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        return ts - pos['entry_ts'] > T
    return entry, exitf
for k in (1, 2):
    for T in (900, 1800, 3600, 7200):
        for sz in (0.01, 0.02):
            e, x = make_time(k, T)
            r = simulate(e, x, sz, 500)
            print(f"k={k} T={T//60}m sz={sz}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
print("== Time exit + catastrophic trail 50% ==")
def make_time_trail(k, T, trail):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        if p <= (1 - trail) * pos['peak']: return True
        return ts - pos['entry_ts'] > T
    return entry, exitf
for T in (1800, 3600):
    for trail in (0.5, 0.7):
        e, x = make_time_trail(2, T, trail)
        r = simulate(e, x, 0.02, 500)
        print(f"T={T//60}m trail={trail}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")

print("== Entry filter: price up Xx since first trade, T=3h, slip=500 ==")
def make_filt(k, trail, mult):
    def entry(m, s, i):
        if i != k: return False
        if mult and s[i][1] < mult * s[0][1]: return False
        return True
    def exitf(pos, ts, p):
        if p <= (1 - trail) * pos['peak']: return True
        if ts - pos['entry_ts'] > 3*3600: return True
        return False
    return entry, exitf
for k in (2, 10):
    for trail in (0.30, 0.35, 0.40):
        for mult in (None, 1.2, 1.5, 2.0):
            e, x = make_filt(k, trail, mult)
            r = simulate(e, x, 0.02, 500)
            print(f"k={k} trail={trail} mult={mult}: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.3f} exTop3 {r['ex_top3']:+.3f} rej {r['rej']}")
