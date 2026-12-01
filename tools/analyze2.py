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
                    series[e['mint']].append((int(e['timestamp']), p, int(e['real_sol_reserves']), e['is_buy'], int(e['sol_amount'])))
    return series
S = load()

# For each coin: features of the first 60s and first 5 trades; outcome = max multiple after that point
def features(s):
    t0 = s[0][0]
    first60 = [x for x in s if x[0] - t0 <= 60]
    first5 = s[:5]
    n60 = len(first60)
    buys60 = sum(1 for x in first60 if x[3])
    vol60 = sum(x[4] for x in first60 if x[3]) / 1e9
    p0 = s[0][1]
    p60 = first60[-1][1] / p0 if first60 else 1.0
    return n60, buys60, vol60, p60

rows = []
for m, s in S.items():
    if len(s) < 5: continue
    n60, buys60, vol60, p60 = features(s)
    # max multiple AFTER the first 60s (from price at 60s)
    base = [x for x in s if x[0] - s[0][0] <= 60]
    pbase = base[-1][1]
    mx = max(x[1] for x in s) / pbase
    rows.append((n60, buys60, vol60, p60, mx))

print('coins with >=5 trades:', len(rows))
def stats(sub, label):
    if not sub: print(label, 'n=0'); return
    n = len(sub)
    f2 = sum(1 for r in sub if r[4] >= 2)/n
    f5 = sum(1 for r in sub if r[4] >= 5)/n
    f10 = sum(1 for r in sub if r[4] >= 10)/n
    print(f"{label}: n={n} P(2x)={f2:.3f} P(5x)={f5:.3f} P(10x)={f10:.3f}")
stats(rows, 'ALL')
stats([r for r in rows if r[3] >= 1.5], 'price +50% in first 60s')
stats([r for r in rows if r[3] >= 2.0], 'price +100% in first 60s')
stats([r for r in rows if r[0] >= 10], '>=10 trades in first 60s')
stats([r for r in rows if r[0] >= 10 and r[3] >= 1.5], '>=10 trades AND +50% in 60s')
stats([r for r in rows if r[2] >= 1.0], 'buy vol >=1 SOL in first 60s')
stats([r for r in rows if r[2] >= 1.0 and r[3] >= 1.5], 'buy vol >=1 SOL AND +50% in 60s')
stats([r for r in rows if r[2] >= 5.0], 'buy vol >=5 SOL in first 60s')
stats([r for r in rows if r[3] < 1.0], 'price DOWN in first 60s')
# buy/sell imbalance in first 5 trades
def imb(s):
    f5 = s[:5]
    return sum(1 for x in f5 if x[3])
stats([r for r in rows if imb(S and [m for m in S if True][0]) >= 0], 'dummy')
# redo with mint mapping
rows2 = []
for m, s in S.items():
    if len(s) < 5: continue
    f5 = s[:5]
    b5 = sum(1 for x in f5 if x[3])
    base = [x for x in s if x[0] - s[0][0] <= 60]
    pbase = base[-1][1]
    mx = max(x[1] for x in s) / pbase
    rows2.append((b5, mx))
stats([r for r in rows2 if r[0] == 5], 'first 5 trades ALL buys')
stats([r for r in rows2 if r[0] <= 2], 'first 5 trades <=2 buys')
