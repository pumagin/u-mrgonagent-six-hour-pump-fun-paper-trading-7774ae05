import gzip, json, glob, math, sys
from collections import defaultdict

# Load per-mint trade series: (ts, price, real_sol, is_buy, sol_amount)
def load():
    series = defaultdict(list)
    creates = {}
    completes = {}
    for f in sorted(glob.glob('/home/hatch/workspace/make-fun/pumpfun-01/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05-kit/dataset/events/*.gz')):
        with gzip.open(f,'rt') as fh:
            for line in fh:
                e = json.loads(line)
                if e['event'] == 'CreateEvent':
                    creates[e['mint']] = int(e['timestamp'])
                elif e['event'] == 'CompleteEvent':
                    completes[e['mint']] = int(e['timestamp'])
                else:
                    p = int(e['virtual_sol_reserves']) / int(e['virtual_token_reserves'])
                    series[e['mint']].append((int(e['timestamp']), p, int(e['real_sol_reserves']), e['is_buy'], int(e['sol_amount'])))
    return series, creates, completes

SERIES, CREATES, COMPLETES = load()
LAM = 1_000_000_000
CURVE_FEE = 0.0125   # 95bps protocol + 30bps creator
TX_FEE = 105_000     # lamports per order

def simulate(entry_rule, exit_rule, size_sol, max_pos=5, verbose=False):
    """entry_rule(mint, trades, i) -> bool (decide buy at trade i, fills at i+2 price)
       exit_rule(state, trades, i) -> 'sell' or None. state: entry_price, entry_idx, entry_ts, peak"""
    cash = 10.0 * LAM
    positions = {}  # mint -> dict(tokens, cost_lamports, entry_price, entry_ts, peak, entry_idx)
    pending_buys = []  # (mint, fill_idx, quote_lamports)
    trades_all = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            trades_all.append((t[0], m, i))
    trades_all.sort()
    # index trades per mint for lookup
    fills = 0; wins = 0; roundtrips = 0; coins_traded = set()
    pnl = 0
    peak_cash = cash; max_dd = 0.0
    # process in time order; buys decided at trade i fill at price of trade i+2 (same mint)
    # To keep it simple: iterate per-mint series, but enforce global max positions by time order.
    # We process events globally; per-mint state tracked.
    per_mint = {m: {'idx': -1, 'pos': None, 'peak': 0, 'entry_i': -1} for m in SERIES}
    # pending buys: list of (fill_ts_order, mint, quote)
    # Instead: process global event stream; maintain per-mint index.
    pending = []  # (mint, quote_lamports, fill_after_idx)
    events = []
    for m, s in SERIES.items():
        for i, t in enumerate(s):
            events.append((t[0], m, i))
    events.sort()
    # For fills, need price at index i+2 of same mint (or last price if beyond)
    def price_at(m, i):
        s = SERIES[m]
        j = min(i, len(s)-1)
        return s[j][1]
    open_pos = 0
    for (ts, m, i) in events:
        s = SERIES[m]
        t = s[i]
        # process pending buys whose fill index reached
        still = []
        for (pm, q, fi) in pending:
            if fi <= i and pm == m:
                # fill buy at price_at(pm, fi)
                p = price_at(pm, fi)
                net_q = q * (1 - CURVE_FEE)
                tokens = net_q / p
                per_mint[pm]['pos'] = {'tokens': tokens, 'cost': q, 'entry_price': p, 'entry_ts': ts, 'peak': p}
                per_mint[pm]['entry_i'] = fi
                cash -= q + TX_FEE
                fills += 1
                coins_traded.add(pm)
                open_pos += 1
            else:
                still.append((pm, q, fi))
        pending = still
        st = per_mint[m]
        # exit check for open position on this mint (on each new trade)
        if st['pos'] is not None:
            p = t[1]
            if p > st['pos']['peak']: st['pos']['peak'] = p
            act = exit_rule(st['pos'], t, i, s)
            if act == 'sell':
                tokens = st['pos']['tokens']
                gross = tokens * p
                net = gross * (1 - CURVE_FEE)
                cash += net - TX_FEE
                pnl += net - TX_FEE - st['pos']['cost']
                roundtrips += 1
                if net - TX_FEE > st['pos']['cost']: wins += 1
                st['pos'] = None
                open_pos -= 1
        # entry check
        if st['pos'] is None and not any(pm == m for pm, _, _ in pending):
            if open_pos + len(pending) < max_pos and entry_rule(m, s, i):
                q = int(size_sol * LAM)
                # max order 1% of real reserve
                cap = int(t[2] * 0.01)
                q = min(q, cap)
                if q >= int(0.01 * LAM) and cash - q - TX_FEE > 0:
                    pending.append((m, q, i+2))
        # drawdown tracking (approx: cash + marked positions at current price)
        # (skip per-event marking for speed; compute at end per coin is enough for screening)
    # close remaining positions at last price
    for m, st in per_mint.items():
        if st['pos'] is not None:
            p = SERIES[m][-1][1]
            tokens = st['pos']['tokens']
            net = tokens * p * (1 - CURVE_FEE)
            cash += net - TX_FEE
            pnl += net - TX_FEE - st['pos']['cost']
            roundtrips += 1
            if net - TX_FEE > st['pos']['cost']: wins += 1
    final = cash / LAM
    return {'final_sol': final, 'pnl_sol': pnl / LAM, 'fills': fills, 'roundtrips': roundtrips,
            'win_rate': wins/roundtrips if roundtrips else 0, 'coins': len(coins_traded)}

# --- Strategy A: buy at 2x from first trade, TP at completion or 4x, SL -30%, time exit 60min
def entry_2x(m, s, i):
    if i < 3: return False
    p0 = s[0][1]
    return s[i][1] >= 2.0 * p0 and s[i-1][1] < 2.0 * p0  # first cross of 2x
def exit_2x(pos, t, i, s):
    p = t[1]
    if p >= 4.0 * pos['entry_price']: return 'sell'
    if p <= 0.70 * pos['entry_price']: return 'sell'
    if t[0] - pos['entry_ts'] > 3600: return 'sell'
    return None

# --- Strategy B: early momentum scalp: buy on +20% in first 5 trades, TP +25%, SL -12%, time exit 10 min
def entry_scalp(m, s, i):
    if i < 2 or i > 30: return False
    p0 = s[0][1]
    return s[i][1] >= 1.20 * p0 and s[i-1][1] < 1.20 * p0
def exit_scalp(pos, t, i, s):
    p = t[1]
    if p >= 1.25 * pos['entry_price']: return 'sell'
    if p <= 0.88 * pos['entry_price']: return 'sell'
    if t[0] - pos['entry_ts'] > 600: return 'sell'
    return None

# --- Strategy C: buy early tiny, TP +100%, SL -20%, time exit 30 min (moonshot lottery)
def entry_moon(m, s, i):
    return i == 2
def exit_moon(pos, t, i, s):
    p = t[1]
    if p >= 2.0 * pos['entry_price']: return 'sell'
    if p <= 0.80 * pos['entry_price']: return 'sell'
    if t[0] - pos['entry_ts'] > 1800: return 'sell'
    return None

for name, er, xr, sz in [
    ('A: buy@2x TP4x SL-30% 60m', entry_2x, exit_2x, 0.05),
    ('B: scalp +20% TP+25% SL-12% 10m', entry_scalp, exit_scalp, 0.05),
    ('C: moon i=2 TP2x SL-20% 30m', entry_moon, exit_moon, 0.02),
]:
    r = simulate(er, xr, sz)
    print(f"{name}: PnL {r['pnl_sol']:+.4f} SOL final {r['final_sol']:.3f} fills {r['fills']} RT {r['roundtrips']} win {r['win_rate']:.2f} coins {r['coins']}")
