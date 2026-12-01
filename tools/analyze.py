import gzip, json, glob, math
from collections import defaultdict

# Per mint: list of (slot, ts, price) where price = virtual_sol/virtual_token (SOL per token)
# and real_sol reserves. Track creates and completes.
series = defaultdict(list)
creates = {}
completes = set()
for f in sorted(glob.glob('/home/hatch/workspace/make-fun/pumpfun-01/u-mrgonagent-six-hour-pump-fun-paper-trading-7774ae05-kit/dataset/events/*.gz')):
    with gzip.open(f,'rt') as fh:
        for line in fh:
            e = json.loads(line)
            if e['event'] == 'CreateEvent':
                creates[e['mint']] = (e['slot'], int(e['timestamp']))
            elif e['event'] == 'CompleteEvent':
                completes.add(e['mint'])
            else:
                p = int(e['virtual_sol_reserves']) / int(e['virtual_token_reserves'])
                series[e['mint']].append((e['slot'], int(e['timestamp']), p, int(e['real_sol_reserves']), e['is_buy']))

print('coins with trades:', len(series))
# For each coin: entry price at first trade, max price multiple, price at end, time to last trade
import statistics
maxmult = []
endmult = []
lifespan_min = []
for m, s in series.items():
    p0 = s[0][2]
    mx = max(x[2] for x in s) / p0
    maxmult.append(mx)
    endmult.append(s[-1][2]/p0)
    lifespan_min.append((s[-1][1]-s[0][1])/60)
maxmult.sort(); endmult.sort()
def pct(a, q):
    return a[int(q*len(a))]
print('max-multiple distribution: p10 %.2f p25 %.2f p50 %.2f p75 %.2f p90 %.2f p99 %.2f max %.1f' % (pct(maxmult,0.10), pct(maxmult,0.25), pct(maxmult,0.5), pct(maxmult,0.75), pct(maxmult,0.9), pct(maxmult,0.99), maxmult[-1]))
print('end-multiple distribution: p10 %.3f p25 %.3f p50 %.3f p75 %.3f p90 %.2f p99 %.2f' % (pct(endmult,0.10), pct(endmult,0.25), pct(endmult,0.5), pct(endmult,0.75), pct(endmult,0.9), pct(endmult,0.99)))
print('frac coins ever 2x: %.3f  5x: %.3f  10x: %.3f  20x: %.3f' % (
    sum(1 for x in maxmult if x>=2)/len(maxmult),
    sum(1 for x in maxmult if x>=5)/len(maxmult),
    sum(1 for x in maxmult if x>=10)/len(maxmult),
    sum(1 for x in maxmult if x>=20)/len(maxmult)))
print('frac coins ending above entry: %.3f' % (sum(1 for x in endmult if x>=1)/len(endmult)))
print('median lifespan min: %.1f  mean: %.1f' % (statistics.median(lifespan_min), statistics.mean(lifespan_min)))
print('completions:', len(completes))
# price of completed coins: max multiple
cm = [max(x[2] for x in series[m])/series[m][0][2] for m in completes if m in series]
cm.sort()
print('completed coins max-mult: median %.1f min %.1f max %.1f' % (statistics.median(cm), cm[0], cm[-1]))
