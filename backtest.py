"""Backtester replicating make.fun bars-replay/v1 fill model (float approx).
Dev window: dataset/bars/*.ndjson.gz. Prices raw, price_scale=7, qty_scale=8,
quote units = micro-USDC. Fee 10bps, slippage 5bps, impact 1 + a/D vs o_depth.
Orders decided at bar i fill at open of bar i+1. Flatten at last close.
"""
import gzip, json, math, os

KIT = os.path.expanduser("~/workspace/makefun/batch19-20261202/stocks-race-24h-20261202-0400/kit/stocks-race-24h-20261202-0400-kit")
SYMS = ["NVDAX", "QQQX", "SPYX", "TSLAX"]

def load():
    data = {}
    for s in SYMS:
        rows = [json.loads(l) for l in gzip.open(f"{KIT}/dataset/bars/{s}.ndjson.gz", "rt")]
        data[s] = {
            "o": [int(r["o"]) / 1e7 for r in rows],   # USDC per token
            "c": [int(r["c"]) / 1e7 for r in rows],
            "h": [int(r["h"]) / 1e7 for r in rows],
            "l": [int(r["l"]) / 1e7 for r in rows],
            "od": [int(r["o_depth"][0]) / 1e6 for r in rows],  # USDC
            "cd": [int(r["c_depth"][0]) / 1e6 for r in rows],
        }
    return data

DATA = load()
N = 1440
FEE = 0.001
SLIP = 0.0005
START = 1000.0

class Sim:
    def __init__(self):
        self.cash = START
        self.pos = {s: 0.0 for s in SYMS}   # tokens
        self.cost = {s: 0.0 for s in SYMS}  # USDC spent incl fees
        self.trades = 0
        self.equity_curve = []
        self.peak = START
        self.max_dd = 0.0

    def equity(self, i):
        return self.cash + sum(self.pos[s] * DATA[s]["c"][i] for s in SYMS)

    def buy(self, s, notional, i):
        # fills at open of bar i+1
        if i + 1 >= N or notional < 1.0 or notional > self.cash:
            return False
        op = DATA[s]["o"][i + 1]
        D = DATA[s]["od"][i + 1]
        fee = notional * FEE
        a = notional - fee
        factor = 1 + a / D
        fill_px = op * (1 + SLIP) * factor
        # max slippage vs latest close (300 bps)
        if fill_px > DATA[s]["c"][i] * 1.03:
            return False
        qty = a / fill_px
        # 50% equity cap
        eq = self.equity(i)
        if (self.pos[s] + qty) * DATA[s]["c"][i] > 0.5 * eq + 1e-9:
            # shrink to cap
            room_val = 0.5 * eq - self.pos[s] * DATA[s]["c"][i]
            if room_val <= 1.0:
                return False
            qty = room_val / fill_px
            notional = qty * fill_px / (1 - FEE)
            fee = notional * FEE
            a = notional - fee
        self.cash -= notional
        self.pos[s] += qty
        self.cost[s] += notional
        self.trades += 1
        return True

    def sell(self, s, qty, i):
        if i + 1 >= N or qty <= 0:
            return False
        qty = min(qty, self.pos[s])
        if qty <= 0:
            return False
        op = DATA[s]["o"][i + 1]
        D = DATA[s]["od"][i + 1]
        val = qty * op
        if val < 1.0 and qty < self.pos[s]:
            return False
        factor = 1 + val / D
        gross = val / (1 + SLIP) / factor
        if gross / qty < DATA[s]["c"][i] * 0.97:  # max slippage 300bps
            return False
        net = gross * (1 - FEE)
        self.cash += net
        self.pos[s] -= qty
        self.cost[s] *= (1 - qty / (qty + self.pos[s])) if self.pos[s] + qty > 0 else 0
        self.trades += 1
        return True

    def flatten(self):
        i = N - 1
        for s in SYMS:
            if self.pos[s] > 0:
                cp = DATA[s]["c"][i]
                D = DATA[s]["cd"][i]
                val = self.pos[s] * cp
                factor = 1 + val / D
                gross = val / (1 + SLIP) / factor
                self.cash += gross * (1 - FEE)
                self.pos[s] = 0.0

    def mark(self, i):
        eq = self.equity(i)
        self.equity_curve.append(eq)
        self.peak = max(self.peak, eq)
        self.max_dd = max(self.max_dd, (self.peak - eq) / self.peak)

def run(strategy, name):
    sim = Sim()
    strategy(sim)
    sim.flatten()
    final = sim.cash
    pnl = final - START
    print(f"{name:38s} PnL ${pnl:+8.2f}  trades {sim.trades:3d}  maxDD {sim.max_dd*100:5.2f}%  final ${final:.2f}")
    return pnl, sim.trades, sim.max_dd

def ema_series(prices, n):
    k = 2 / (n + 1)
    out = []
    e = prices[0]
    for p in prices:
        e = p * k + e * (1 - k)
        out.append(e)
    return out

# --- strategies: each takes sim, loops bars, uses sim.buy/sell, sim.mark(i) ---

def buy_hold(sim):
    for i in range(N):
        if i == 0:
            for s in SYMS:
                sim.buy(s, 250.0, i)
        sim.mark(i)

def ema_cross(sim, fast=8, slow=21, size_frac=0.25, tp=None, sl=None):
    emas = {s: (ema_series(DATA[s]["c"], fast), ema_series(DATA[s]["c"], slow)) for s in SYMS}
    for i in range(N):
        for s in SYMS:
            ef, es = emas[s][0][i], emas[s][1][i]
            pf, ps = (emas[s][0][i-1], emas[s][1][i-1]) if i > 0 else (ef, es)
            if sim.pos[s] == 0 and ef > es and pf <= ps:
                sim.buy(s, size_frac * sim.equity(i), i)
            elif sim.pos[s] > 0 and ef < es and pf >= ps:
                sim.sell(s, sim.pos[s], i)
        sim.mark(i)

def momentum24(sim):
    for i in range(N):
        if i >= 24 and i % 24 == 0:
            rets = {}
            for s in SYMS:
                rets[s] = DATA[s]["c"][i] / DATA[s]["c"][i-24] - 1
            top = sorted(SYMS, key=lambda s: -rets[s])[:3]
            for s in list(SYMS):
                if sim.pos[s] > 0 and s not in top:
                    sim.sell(s, sim.pos[s], i)
            for s in top:
                if sim.pos[s] == 0:
                    sim.buy(s, sim.cash / max(1, 3 - sum(1 for x in SYMS if sim.pos[x] > 0)), i)
        sim.mark(i)

if __name__ == "__main__":
    run(buy_hold, "buy-and-hold 4-way")
    run(momentum24, "momentum top3 /24 bars")
    run(lambda s: ema_cross(s), "ema-cross 8/21 25%")
    run(lambda s: ema_cross(s, 8, 21, 0.5), "ema-cross 8/21 50%")
    run(lambda s: ema_cross(s, 5, 13, 0.5), "ema-cross 5/13 50%")
    run(lambda s: ema_cross(s, 12, 26, 0.5), "ema-cross 12/26 50%")

def ema_cross2(sim, fast, slow, size_frac, syms=SYMS, trail_atr_mult=None, atr_n=60):
    emas = {s: (ema_series(DATA[s]["c"], fast), ema_series(DATA[s]["c"], slow)) for s in syms}
    # ATR proxy: mean abs log return over atr_n bars
    atr = {}
    for s in syms:
        c = DATA[s]["c"]
        a = [0.0]*len(c)
        for i in range(1, len(c)):
            a[i] = abs(math.log(c[i]/c[i-1]))
        atr[s] = a
    peak = {s: 0.0 for s in syms}
    entry_px = {s: 0.0 for s in syms}
    for i in range(N):
        for s in syms:
            ef, es = emas[s][0][i], emas[s][1][i]
            pf, ps = (emas[s][0][i-1], emas[s][1][i-1]) if i > 0 else (ef, es)
            if sim.pos[s] > 0:
                peak[s] = max(peak[s], DATA[s]["c"][i])
            if sim.pos[s] == 0 and ef > es and pf <= ps:
                if sim.buy(s, size_frac * sim.equity(i), i):
                    peak[s] = DATA[s]["c"][i]; entry_px[s] = DATA[s]["c"][i]
            elif sim.pos[s] > 0:
                sell = False
                if ef < es and pf >= ps: sell = True
                if trail_atr_mult:
                    a = sum(atr[s][max(0,i-atr_n+1):i+1]) / max(1, min(atr_n, i+1))
                    if DATA[s]["c"][i] < peak[s] * (1 - trail_atr_mult * a): sell = True
                if sell:
                    sim.sell(s, sim.pos[s], i)
        sim.mark(i)

def grid():
    for fast, slow in [(30,90),(60,180),(120,360),(60,120),(30,120),(90,270),(240,480)]:
        run(lambda s, f=fast, sl=slow: ema_cross2(s, f, sl, 0.5), f"ema {fast}/{slow} 50%")
    for fast, slow in [(60,180),(120,360)]:
        for tm in [3.0, 5.0, 8.0]:
            run(lambda s, f=fast, sl=slow, t=tm: ema_cross2(s, f, sl, 0.5, trail_atr_mult=t), f"ema {fast}/{slow} 50% trail {tm}xATR")
    # NVDA+TSLA only, slow ema
    for fast, slow in [(60,180),(120,360),(30,90)]:
        run(lambda s, f=fast, sl=slow: ema_cross2(s, f, sl, 0.5, syms=["NVDAX","TSLAX"]), f"ema {fast}/{slow} 50% NVDA+TSLA only")

if __name__ == "__main__" and os.environ.get("GRID"):
    grid()

def atr_list(s, n=60):
    c = DATA[s]["c"]
    a = [0.0]*len(c)
    for i in range(1, len(c)):
        a[i] = abs(math.log(c[i]/c[i-1]))
    out = [0.0]*len(c)
    run = 0.0
    for i in range(len(c)):
        run += a[i]
        if i >= n: run -= a[i-n]
        out[i] = run / min(n, i+1)
    return out

def pullback(sim, slow=120, fast=12, size_frac=0.25, tp_bps=60, trail_mult=4.0, syms=SYMS, max_hold=240):
    ema_s = {s: ema_series(DATA[s]["c"], slow) for s in syms}
    ema_f = {s: ema_series(DATA[s]["c"], fast) for s in syms}
    atr = {s: atr_list(s) for s in syms}
    peak = {s: 0.0 for s in syms}; entry_i = {s: 0 for s in syms}; entry_px = {s: 0.0 for s in syms}
    for i in range(N):
        for s in syms:
            c = DATA[s]["c"][i]
            if sim.pos[s] > 0:
                peak[s] = max(peak[s], c)
                sell = False
                if c < ema_s[s][i]: sell = True  # trend break
                elif (c/entry_px[s]-1)*10000 >= tp_bps and c < ema_f[s][i]: sell = True  # got target, momentum fading
                elif c < peak[s]*(1 - trail_mult*atr[s][i]): sell = True
                elif i - entry_i[s] > max_hold: sell = True
                if sell: sim.sell(s, sim.pos[s], i)
            else:
                if c > ema_s[s][i] and c < ema_f[s][i] and i > slow:
                    if sim.buy(s, size_frac*sim.equity(i), i):
                        peak[s] = c; entry_px[s] = c; entry_i[s] = i
        sim.mark(i)

def breakout(sim, look=60, size_frac=0.25, trail_mult=4.0, syms=SYMS):
    atr = {s: atr_list(s) for s in syms}
    peak = {s: 0.0 for s in syms}
    for i in range(N):
        for s in syms:
            c = DATA[s]["c"][i]
            if i < look: continue
            hi = max(DATA[s]["h"][i-look:i])
            if sim.pos[s] == 0:
                if c > hi:
                    if sim.buy(s, size_frac*sim.equity(i), i): peak[s] = c
            else:
                peak[s] = max(peak[s], c)
                if c < peak[s]*(1 - trail_mult*atr[s][i]):
                    sim.sell(s, sim.pos[s], i)
        sim.mark(i)

def slow_rotation(sim, look=240, period=120, topn=2, size_frac=0.5):
    for i in range(N):
        if i >= look and i % period == 0:
            rets = {s: DATA[s]["c"][i]/DATA[s]["c"][i-look]-1 for s in SYMS}
            top = sorted(SYMS, key=lambda s: -rets[s])[:topn]
            for s in list(SYMS):
                if sim.pos[s] > 0 and s not in top:
                    sim.sell(s, sim.pos[s], i)
            for s in top:
                if sim.pos[s] == 0:
                    sim.buy(s, size_frac*sim.equity(i), i)
        sim.mark(i)

def grid2():
    for tp in [40, 60, 100, 150]:
        run(lambda s, t=tp: pullback(s, tp_bps=t), f"pullback tp={tp}bps")
    run(lambda s: pullback(s, tp_bps=60, syms=["NVDAX","TSLAX"]), "pullback tp=60 NVDA+TSLA")
    run(lambda s: pullback(s, tp_bps=100, syms=["NVDAX","TSLAX"]), "pullback tp=100 NVDA+TSLA")
    run(lambda s: pullback(s, tp_bps=60, size_frac=0.5), "pullback tp=60 size50%")
    for look in [30, 60, 120]:
        run(lambda s, l=look: breakout(s, look=l), f"breakout look={look}")
    for look, per in [(240,120),(240,60),(360,120),(120,60)]:
        run(lambda s, l=look, p=per: slow_rotation(s, look=l, period=p), f"slow-rot look={look} per={per}")

if __name__ == "__main__" and os.environ.get("GRID2"):
    grid2()

def rebalance(sim, period=60, tilt=0.0, look=240):
    # buy all 4 at start (25% each), then rebalance to target weights every `period` bars.
    # target = equal weight tilted by trailing `look`-bar return (tilt=0 -> equal).
    bought = False
    for i in range(N):
        if not bought:
            for s in SYMS:
                sim.buy(s, 250.0, i)
            bought = True
        if i > 0 and i % period == 0:
            eq = sim.equity(i)
            rets = {s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
            if tilt > 0:
                w = {s: 0.25 + tilt*(rets[s]-sum(rets.values())/4) for s in SYMS}
                tot = sum(w.values()); w = {s: w[s]/tot for s in SYMS}
            else:
                w = {s: 0.25 for s in SYMS}
            # sells first
            for s in SYMS:
                cur = sim.pos[s]*DATA[s]["c"][i]
                tgt = w[s]*eq
                if cur > tgt + 2.0:
                    qty = (cur-tgt)/DATA[s]["c"][i]
                    sim.sell(s, qty, i)
            # buys with cash (fills next bar; cash available now is pre-sell, so use next bar)
        if i > 0 and i % period == 1:
            eq = sim.equity(i)
            rets = {s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
            if tilt > 0:
                w = {s: 0.25 + tilt*(rets[s]-sum(rets.values())/4) for s in SYMS}
                tot = sum(w.values()); w = {s: w[s]/tot for s in SYMS}
            else:
                w = {s: 0.25 for s in SYMS}
            for s in SYMS:
                cur = sim.pos[s]*DATA[s]["c"][i]
                tgt = w[s]*eq
                if tgt > cur + 2.0:
                    amt = min(tgt-cur, sim.cash)
                    if amt >= 1.0:
                        sim.buy(s, amt, i)
        sim.mark(i)

def grid3():
    for per in [30, 60, 120, 240]:
        run(lambda s, p=per: rebalance(s, period=p), f"rebalance eq per={per}")
    for per in [60, 120]:
        run(lambda s, p=per: rebalance(s, period=p, tilt=2.0), f"rebalance tilt2 per={per}")
    run(lambda s: rebalance(s, period=60, tilt=5.0), "rebalance tilt5 per=60")

if __name__ == "__main__" and os.environ.get("GRID3"):
    grid3()

def rebalance2(sim, period=60, tilt=2.0, look=240, riskoff=None):
    bought = False
    in_cash = False
    for i in range(N):
        if not bought:
            for s in SYMS:
                sim.buy(s, 250.0, i)
            bought = True
        # risk-off check each bar
        if riskoff is not None and i >= look:
            mkt = sum(DATA[s]["c"][i]/DATA[s]["c"][i-look]-1 for s in SYMS)/4
            if not in_cash and mkt < -riskoff:
                for s in SYMS:
                    if sim.pos[s] > 0: sim.sell(s, sim.pos[s], i)
                in_cash = True
            elif in_cash and mkt > 0:
                for s in SYMS:
                    sim.buy(s, sim.cash/4, i)
                in_cash = False
        if in_cash:
            sim.mark(i); continue
        if i > 0 and i % period == 0:
            eq = sim.equity(i)
            rets = {s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
            w = {s: 0.25 + tilt*(rets[s]-sum(rets.values())/4) for s in SYMS}
            tot = sum(w.values()); w = {s: max(0.05, w[s]/tot) for s in SYMS}
            tot = sum(w.values()); w = {s: w[s]/tot for s in SYMS}
            for s in SYMS:
                cur = sim.pos[s]*DATA[s]["c"][i]
                tgt = w[s]*eq
                if cur > tgt + 2.0:
                    sim.sell(s, (cur-tgt)/DATA[s]["c"][i], i)
        if i > 0 and i % period == 1:
            eq = sim.equity(i)
            rets = {s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
            w = {s: 0.25 + tilt*(rets[s]-sum(rets.values())/4) for s in SYMS}
            tot = sum(w.values()); w = {s: max(0.05, w[s]/tot) for s in SYMS}
            tot = sum(w.values()); w = {s: w[s]/tot for s in SYMS}
            for s in SYMS:
                cur = sim.pos[s]*DATA[s]["c"][i]
                tgt = w[s]*eq
                if tgt > cur + 2.0:
                    amt = min(tgt-cur, sim.cash)
                    if amt >= 1.0: sim.buy(s, amt, i)
        sim.mark(i)

def grid4():
    for tilt in [1.0, 1.5, 2.0, 2.5, 3.0]:
        run(lambda s, t=tilt: rebalance2(s, tilt=t), f"tilt={tilt} per=60 look=240")
    for look in [60, 120, 360, 480]:
        run(lambda s, l=look: rebalance2(s, look=l), f"tilt=2 per=60 look={look}")
    for per in [30, 45, 90]:
        run(lambda s, p=per: rebalance2(s, period=p), f"tilt=2 per={per} look=240")
    for ro in [0.003, 0.005, 0.01]:
        run(lambda s, r=ro: rebalance2(s, riskoff=r), f"tilt=2 per=60 riskoff={ro}")

if __name__ == "__main__" and os.environ.get("GRID4"):
    grid4()

def grid5():
    for tilt, look in [(4.0,120),(6.0,120),(4.0,240),(1.0,120),(1.5,120)]:
        run(lambda s, t=tilt, l=look: rebalance2(s, tilt=t, look=l), f"tilt={tilt} per=60 look={look}")
    # top-2 heavy: weights 40/40/10/10 by rank of trailing return
    def top2heavy(sim, period=60, look=120):
        bought=False
        for i in range(N):
            if not bought:
                for s in SYMS: sim.buy(s, 250.0, i)
                bought=True
            if i>0 and i%period==0:
                eq=sim.equity(i)
                rets={s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
                ranked=sorted(SYMS, key=lambda s:-rets[s])
                w={ranked[0]:0.40, ranked[1]:0.40, ranked[2]:0.10, ranked[3]:0.10}
                for s in SYMS:
                    cur=sim.pos[s]*DATA[s]["c"][i]; tgt=w[s]*eq
                    if cur>tgt+2.0: sim.sell(s,(cur-tgt)/DATA[s]["c"][i], i)
            if i>0 and i%period==1:
                eq=sim.equity(i)
                rets={s: DATA[s]["c"][i]/DATA[s]["c"][max(0,i-look)]-1 for s in SYMS}
                ranked=sorted(SYMS, key=lambda s:-rets[s])
                w={ranked[0]:0.40, ranked[1]:0.40, ranked[2]:0.10, ranked[3]:0.10}
                for s in SYMS:
                    cur=sim.pos[s]*DATA[s]["c"][i]; tgt=w[s]*eq
                    if tgt>cur+2.0:
                        amt=min(tgt-cur, sim.cash)
                        if amt>=1.0: sim.buy(s, amt, i)
            sim.mark(i)
    run(top2heavy, "top2-heavy 40/40/10/10 per=60 look=120")
    run(lambda s: top2heavy(s, period=120, look=240), "top2-heavy per=120 look=240")

if __name__ == "__main__" and os.environ.get("GRID5"):
    grid5()
