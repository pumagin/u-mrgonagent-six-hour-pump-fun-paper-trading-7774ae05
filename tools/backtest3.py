import sys
sys.path.insert(0, '/home/hatch/workspace/make-fun/pumpfun-v2/tools')
from backtest2 import simulate, SERIES

# Family 4: buy at trade k, NO take-profit (or very high), fixed SL from entry, long time exit
def make_hold(k, sl, tp, T, min_first_buy=0.0):
    def entry(m, s, i):
        if i != k: return False
        if min_first_buy and s[0][4] < min_first_buy * 1e9: return False
        return True
    def exitf(pos, ts, p):
        if tp and p >= tp * pos['entry_price']: return True
        if p <= sl * pos['entry_price']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf

print("== Family 4: buy@k, no/low TP, SL from entry, long hold ==")
for k in (1, 2):
    for sl, tp, T in [(0.80, None, 6*3600), (0.70, None, 6*3600), (0.85, None, 6*3600),
                      (0.80, 10.0, 6*3600), (0.75, 5.0, 6*3600), (0.80, None, 3600)]:
        e, x = make_hold(k, sl, tp, T)
        r = simulate(e, x, 0.01)
        print(f"k={k} SL={sl} TP={tp} T={T//3600}h: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.2f} exTop3 {r['ex_top3']:+.3f}")

print("== Family 4b: trailing stop (sell X% below peak), no TP ==")
def make_trail(k, trail, T):
    def entry(m, s, i): return i == k
    def exitf(pos, ts, p):
        if p <= (1 - trail) * pos['peak']: return True
        if ts - pos['entry_ts'] > T: return True
        return False
    return entry, exitf
for k in (1, 2):
    for trail, T in [(0.20, 6*3600), (0.30, 6*3600), (0.15, 6*3600), (0.25, 3600)]:
        e, x = make_trail(k, trail, T)
        r = simulate(e, x, 0.01)
        print(f"k={k} trail={trail} T={T//3600}h: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.2f} exTop3 {r['ex_top3']:+.3f}")

print("== Family 4c: first-buy size filter ==")
for minfb in (0.2, 0.5, 1.0):
    e, x = make_hold(1, 0.80, None, 6*3600, min_first_buy=minfb)
    r = simulate(e, x, 0.01)
    print(f"minFirstBuy={minfb} SOL: PnL {r['pnl']:+.3f} RT {r['rts']} win {r['win']:.2f} coins {r['coins']} DD {r['dd']:.2f} exTop3 {r['ex_top3']:+.3f}")
