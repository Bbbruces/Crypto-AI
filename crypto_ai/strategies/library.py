"""The agent zoo: 60+ strategies, each implementing a published trading theory.

Defaults follow the original publication or common practice; ``space`` bounds
are used by the tournament to mutate parameters.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .base import Strategy
from .indicators import (atr, ema, hold_for, latch, log_returns, rolling_vol, rsi, sma,
                         true_range, wma, zscore)

I, F = "int", "float"


def _vol(df, n=72):
    return rolling_vol(df["close"], n)


# ════════════════════════════════════════════════════════════════════════════
# TREND FOLLOWING / MOMENTUM
# ════════════════════════════════════════════════════════════════════════════

class TimeSeriesMomentum(Strategy):
    name, category = "momentum", "trend"
    theory = "Time-series momentum — Moskowitz, Ooi & Pedersen (2012), J. Financial Economics"
    defaults = {"h1": 24, "h2": 72, "h3": 168, "vol_window": 72}
    space = {"h1": (6, 60, I), "h2": (30, 200, I), "h3": (100, 400, I), "vol_window": (24, 200, I)}

    def compute(self, df):
        logp = np.log(df["close"])
        vol = logp.diff().rolling(self.p["vol_window"]).std()
        hs = (self.p["h1"], self.p["h2"], self.p["h3"])
        return sum(np.tanh((logp - logp.shift(h)) / (vol * np.sqrt(h))) for h in hs) / 3


class DonchianBreakout(Strategy):
    name, category = "breakout", "trend"
    theory = "Donchian channel breakout — Richard Donchian (1960s); Turtle trading system 1"
    defaults = {"entry": 96, "exit": 48}
    space = {"entry": (20, 200, I), "exit": (10, 100, I)}

    def compute(self, df):
        e, x = self.p["entry"], self.p["exit"]
        c = df["close"]
        return latch(c > df["high"].rolling(e).max().shift(1), c < df["low"].rolling(x).min().shift(1),
                     c < df["low"].rolling(e).min().shift(1), c > df["high"].rolling(x).max().shift(1))


class TurtleSystem2(DonchianBreakout):
    name = "turtle_55"
    theory = "Turtle trading system 2 (55/20 breakout) — Dennis & Eckhardt (1983), per C. Faith (2007)"
    defaults = {"entry": 55, "exit": 20}


class MovingAverageTrend(Strategy):
    name, category = "trend_ma", "trend"
    theory = "Dual EMA trend filter — exponential smoothing (Brown 1956) applied as trend rule"
    defaults = {"fast": 24, "slow": 120}
    space = {"fast": (5, 60, I), "slow": (40, 300, I)}

    def compute(self, df):
        c = df["close"]
        spread = ema(c, self.p["fast"]) - ema(c, self.p["slow"])
        return np.tanh(spread / (c.diff().rolling(self.p["slow"]).std() * np.sqrt(self.p["fast"])))


class SMACross(Strategy):
    name, category = "sma_cross", "trend"
    theory = "Golden/death cross moving-average rule — Brock, Lakonishok & LeBaron (1992), J. Finance"
    defaults = {"fast": 50, "slow": 200}
    space = {"fast": (10, 100, I), "slow": (60, 400, I)}

    def compute(self, df):
        return np.sign(sma(df["close"], self.p["fast"]) - sma(df["close"], self.p["slow"]))


class MACD(Strategy):
    name, category = "macd", "trend"
    theory = "MACD — Gerald Appel (1979)"
    defaults = {"fast": 12, "slow": 26, "signal": 9}
    space = {"fast": (5, 30, I), "slow": (15, 80, I), "signal": (3, 20, I)}

    def compute(self, df):
        c = df["close"]
        line = ema(c, self.p["fast"]) - ema(c, self.p["slow"])
        hist = line - ema(line, self.p["signal"])
        return np.tanh(hist / (hist.rolling(100, min_periods=20).std() + 1e-12))


class ADXTrend(Strategy):
    name, category = "adx_dmi", "trend"
    theory = "Directional Movement Index / ADX — J. Welles Wilder (1978), New Concepts in Technical Trading Systems"
    defaults = {"n": 14, "threshold": 25.0}
    space = {"n": (7, 40, I), "threshold": (15.0, 40.0, F)}

    def compute(self, df):
        n = self.p["n"]
        up, dn = df["high"].diff(), -df["low"].diff()
        plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
        minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
        a = atr(df, n)
        plus_di = 100 * pd.Series(plus_dm, df.index).ewm(alpha=1 / n, adjust=False).mean() / a
        minus_di = 100 * pd.Series(minus_dm, df.index).ewm(alpha=1 / n, adjust=False).mean() / a
        dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di + 1e-12)
        adx = dx.ewm(alpha=1 / n, adjust=False).mean()
        return np.where(adx > self.p["threshold"], np.sign(plus_di - minus_di), 0.0)


class ParabolicSAR(Strategy):
    name, category = "parabolic_sar", "trend"
    theory = "Parabolic stop-and-reverse — J. Welles Wilder (1978)"
    defaults = {"step": 0.02, "max_step": 0.2}
    space = {"step": (0.005, 0.05, F), "max_step": (0.1, 0.4, F)}

    @property
    def warmup(self):
        return 30

    def compute(self, df):
        h, lo = df["high"].to_numpy(), df["low"].to_numpy()
        out = np.zeros(len(df))
        if len(df) < 2:
            return out
        trend, sar, ep, af = 1, lo[0], h[0], self.p["step"]
        for i in range(1, len(df)):
            sar = sar + af * (ep - sar)
            if trend == 1:
                sar = min(sar, lo[i - 1], lo[i - 2] if i > 1 else lo[i - 1])
                if lo[i] < sar:
                    trend, sar, ep, af = -1, ep, lo[i], self.p["step"]
                elif h[i] > ep:
                    ep, af = h[i], min(af + self.p["step"], self.p["max_step"])
            else:
                sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
                if h[i] > sar:
                    trend, sar, ep, af = 1, ep, h[i], self.p["step"]
                elif lo[i] < ep:
                    ep, af = lo[i], min(af + self.p["step"], self.p["max_step"])
            out[i] = trend
        return out


class Supertrend(Strategy):
    name, category = "supertrend", "trend"
    theory = "Supertrend ATR bands — Olivier Seban (2000s), built on Wilder's ATR (1978)"
    defaults = {"n": 10, "mult": 3.0}
    space = {"n": (5, 40, I), "mult": (1.5, 5.0, F)}

    def compute(self, df):
        a = atr(df, self.p["n"]).to_numpy()
        mid = ((df["high"] + df["low"]) / 2).to_numpy()
        c = df["close"].to_numpy()
        up, dn = mid + self.p["mult"] * a, mid - self.p["mult"] * a
        out = np.zeros(len(df))
        trend, fu, fd = 1, up[0], dn[0]
        for i in range(1, len(df)):
            fu = up[i] if (up[i] < fu or c[i - 1] > fu) else fu
            fd = dn[i] if (dn[i] > fd or c[i - 1] < fd) else fd
            if trend == 1 and c[i] < fd:
                trend = -1
            elif trend == -1 and c[i] > fu:
                trend = 1
            out[i] = trend
        return out


class Ichimoku(Strategy):
    name, category = "ichimoku", "trend"
    theory = "Ichimoku Kinko Hyo — Goichi Hosoda (1969)"
    defaults = {"tenkan": 9, "kijun": 26, "senkou": 52}
    space = {"tenkan": (5, 20, I), "kijun": (15, 60, I), "senkou": (30, 120, I)}

    def compute(self, df):
        h, lo, c = df["high"], df["low"], df["close"]
        mid = lambda n: (h.rolling(n).max() + lo.rolling(n).min()) / 2  # noqa: E731
        tenkan, kijun = mid(self.p["tenkan"]), mid(self.p["kijun"])
        span_a = ((tenkan + kijun) / 2).shift(self.p["kijun"])
        span_b = mid(self.p["senkou"]).shift(self.p["kijun"])
        top, bot = np.maximum(span_a, span_b), np.minimum(span_a, span_b)
        bull = (c > top) & (tenkan > kijun)
        bear = (c < bot) & (tenkan < kijun)
        return np.where(bull, 1.0, np.where(bear, -1.0, 0.0))


class Aroon(Strategy):
    name, category = "aroon", "trend"
    theory = "Aroon oscillator — Tushar Chande (1995)"
    defaults = {"n": 25}
    space = {"n": (10, 100, I)}

    def compute(self, df):
        n = self.p["n"]
        up = df["high"].rolling(n + 1).apply(np.argmax, raw=True) / n
        dn = df["low"].rolling(n + 1).apply(np.argmin, raw=True) / n
        return up - dn


class KAMATrend(Strategy):
    name, category = "kama", "trend"
    theory = "Kaufman Adaptive Moving Average — Perry Kaufman (1995), Smarter Trading"
    defaults = {"n": 10, "fast": 2, "slow": 30}
    space = {"n": (5, 40, I), "fast": (2, 6, I), "slow": (15, 80, I)}

    def compute(self, df):
        c = df["close"].to_numpy()
        n = self.p["n"]
        fsc, ssc = 2 / (self.p["fast"] + 1), 2 / (self.p["slow"] + 1)
        kama = np.full(len(c), np.nan)
        if len(c) <= n:
            return np.zeros(len(c))
        kama[n] = c[n]
        absdiff = np.abs(np.diff(c, prepend=c[0]))
        for i in range(n + 1, len(c)):
            er = abs(c[i] - c[i - n]) / (absdiff[i - n + 1:i + 1].sum() + 1e-12)
            sc = (er * (fsc - ssc) + ssc) ** 2
            kama[i] = kama[i - 1] + sc * (c[i] - kama[i - 1])
        slope = pd.Series(kama).diff(3).to_numpy()
        return np.tanh(slope / (pd.Series(c).diff().rolling(50, min_periods=10).std().to_numpy() + 1e-12))


class HullMA(Strategy):
    name, category = "hull_ma", "trend"
    theory = "Hull moving average — Alan Hull (2005)"
    defaults = {"n": 55}
    space = {"n": (10, 150, I)}

    def compute(self, df):
        c, n = df["close"], self.p["n"]
        hma = wma(2 * wma(c, n // 2) - wma(c, n), int(np.sqrt(n)))
        return np.sign(hma.diff())


class TRIX(Strategy):
    name, category = "trix", "trend"
    theory = "TRIX triple-smoothed momentum — Jack Hutson (1983), Technical Analysis of Stocks & Commodities"
    defaults = {"n": 15, "signal": 9}
    space = {"n": (6, 50, I), "signal": (3, 20, I)}

    def compute(self, df):
        t = ema(ema(ema(np.log(df["close"]), self.p["n"]), self.p["n"]), self.p["n"]).diff()
        return np.sign(t - ema(t, self.p["signal"]))


class KeltnerBreakout(Strategy):
    name, category = "keltner_breakout", "trend"
    theory = "Keltner channel breakout — Chester Keltner (1960), modernised by Linda Raschke"
    defaults = {"n": 20, "mult": 2.0}
    space = {"n": (10, 80, I), "mult": (1.0, 3.5, F)}

    def compute(self, df):
        c = df["close"]
        mid, a = ema(c, self.p["n"]), atr(df, self.p["n"])
        return latch(c > mid + self.p["mult"] * a, c < mid, c < mid - self.p["mult"] * a, c > mid)


class BollingerBreakout(Strategy):
    name, category = "bollinger_breakout", "trend"
    theory = "Bollinger band breakout — John Bollinger (1980s), Bollinger on Bollinger Bands (2001)"
    defaults = {"n": 20, "k": 2.0}
    space = {"n": (10, 100, I), "k": (1.0, 3.0, F)}

    def compute(self, df):
        c = df["close"]
        m, s = sma(c, self.p["n"]), c.rolling(self.p["n"]).std()
        return latch(c > m + self.p["k"] * s, c < m, c < m - self.p["k"] * s, c > m)


class LinRegSlope(Strategy):
    name, category = "linreg_slope", "trend"
    theory = "OLS trend t-statistic — classic regression trend test (e.g. Bryhn & Dimberg 2011)"
    defaults = {"n": 48}
    space = {"n": (12, 200, I)}

    def compute(self, df):
        n = self.p["n"]
        y = np.log(df["close"])
        x = np.arange(n, dtype=float)
        xm = x - x.mean()

        def tstat(w):
            b = np.dot(xm, w - w.mean()) / np.dot(xm, xm)
            resid = w - w.mean() - b * xm
            se = np.sqrt(resid.var() / np.dot(xm, xm) + 1e-18)
            return b / se

        return np.tanh(y.rolling(n).apply(tstat, raw=True) / 4)


class Vortex(Strategy):
    name, category = "vortex", "trend"
    theory = "Vortex indicator — Botes & Siepman (2010), Technical Analysis of Stocks & Commodities"
    defaults = {"n": 14}
    space = {"n": (7, 60, I)}

    def compute(self, df):
        n = self.p["n"]
        vmp = (df["high"] - df["low"].shift(1)).abs().rolling(n).sum()
        vmm = (df["low"] - df["high"].shift(1)).abs().rolling(n).sum()
        tr = true_range(df).rolling(n).sum()
        return np.tanh(3 * (vmp - vmm) / tr)


class ElderRay(Strategy):
    name, category = "elder_ray", "trend"
    theory = "Elder-ray bull/bear power — Alexander Elder (1989), Trading for a Living"
    defaults = {"n": 13}
    space = {"n": (5, 50, I)}

    def compute(self, df):
        e = ema(df["close"], self.p["n"])
        bull, bear = df["high"] - e, df["low"] - e
        rising = e.diff() > 0
        return np.where(rising & (bear < 0) & (bear > bear.shift(1)), 1.0,
                        np.where(~rising & (bull > 0) & (bull < bull.shift(1)), -1.0,
                                 np.where(rising, 0.5, -0.5)))


class Coppock(Strategy):
    name, category = "coppock", "trend"
    theory = "Coppock curve — Edwin Coppock (1962), Barron's"
    defaults = {"roc1": 84, "roc2": 66, "wma": 60}
    space = {"roc1": (20, 200, I), "roc2": (15, 150, I), "wma": (10, 120, I)}

    def compute(self, df):
        c = df["close"]
        cc = wma(c.pct_change(self.p["roc1"]) + c.pct_change(self.p["roc2"]), self.p["wma"])
        return np.sign(cc.diff())


class KST(Strategy):
    name, category = "kst", "trend"
    theory = "Know Sure Thing — Martin Pring (1992), Stocks & Commodities"
    defaults = {"scale": 6}
    space = {"scale": (2, 20, I)}

    def compute(self, df):
        c, k = df["close"], self.p["scale"]
        rocs = [(10, 10, 1), (15, 10, 2), (20, 10, 3), (30, 15, 4)]
        kst = sum(sma(c.pct_change(r * k), s * k) * w for r, s, w in rocs)
        return np.sign(kst - sma(kst, 9 * k))


class TEMACross(Strategy):
    name, category = "tema_cross", "trend"
    theory = "Triple exponential moving average — Patrick Mulloy (1994), Stocks & Commodities"
    defaults = {"fast": 20, "slow": 80}
    space = {"fast": (5, 60, I), "slow": (30, 250, I)}

    def compute(self, df):
        def tema(s, n):
            e1 = ema(s, n)
            e2 = ema(e1, n)
            return 3 * e1 - 3 * e2 + ema(e2, n)
        return np.sign(tema(df["close"], self.p["fast"]) - tema(df["close"], self.p["slow"]))


class ChandelierExit(Strategy):
    name, category = "chandelier", "trend"
    theory = "Chandelier exit (ATR trailing stop) — Charles LeBeau & David Lucas (1992)"
    defaults = {"n": 22, "mult": 3.0}
    space = {"n": (10, 80, I), "mult": (1.5, 5.0, F)}

    def compute(self, df):
        n, a = self.p["n"], atr(df, self.p["n"]) * self.p["mult"]
        c = df["close"]
        long_stop = df["high"].rolling(n).max() - a
        short_stop = df["low"].rolling(n).min() + a
        hh = c >= df["high"].rolling(n).max().shift(1)
        ll = c <= df["low"].rolling(n).min().shift(1)
        return latch(hh, c < long_stop.shift(1), ll, c > short_stop.shift(1))


class HeikinAshi(Strategy):
    name, category = "heikin_ashi", "trend"
    theory = "Heikin-Ashi candles — Munehisa Homma (18th c.), popularised by Dan Valcu (2004)"
    defaults = {"smooth": 3}
    space = {"smooth": (1, 10, I)}

    def compute(self, df):
        ha_close = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
        o = df["open"].to_numpy().copy()
        hc = ha_close.to_numpy()
        for i in range(1, len(o)):
            o[i] = (o[i - 1] + hc[i - 1]) / 2
        body = pd.Series(hc - o, index=df.index)
        return np.sign(body.rolling(self.p["smooth"]).mean())


class HighProximity(Strategy):
    name, category = "high_proximity", "trend"
    theory = "52-week-high momentum — George & Hwang (2004), J. Finance"
    defaults = {"n": 2190, "lo": 0.7}
    space = {"n": (200, 2500, I), "lo": (0.5, 0.9, F)}

    @property
    def warmup(self):
        return 200

    def compute(self, df):
        ratio = df["close"] / df["high"].rolling(self.p["n"], min_periods=200).max()
        return ((ratio - self.p["lo"]) / (1 - self.p["lo"]) * 2 - 1).clip(-1, 1)


class DowTheory(Strategy):
    name, category = "dow_theory", "trend"
    theory = "Dow theory: higher highs & higher lows — Charles Dow / William Hamilton (1900s)"
    defaults = {"n": 30}
    space = {"n": (10, 120, I)}

    def compute(self, df):
        n = self.p["n"]
        hh = df["high"].rolling(n).max()
        ll = df["low"].rolling(n).min()
        up = (hh > hh.shift(n)) & (ll > ll.shift(n))
        dn = (hh < hh.shift(n)) & (ll < ll.shift(n))
        return np.where(up, 1.0, np.where(dn, -1.0, 0.0))


class MARibbon(Strategy):
    name, category = "ma_ribbon", "trend"
    theory = "Moving-average ribbon alignment — Daryl Guppy multiple moving averages (GMMA, 1990s)"
    defaults = {"base": 10, "count": 6}
    space = {"base": (3, 30, I), "count": (3, 10, I)}

    def compute(self, df):
        mas = [ema(df["close"], self.p["base"] * (i + 1)) for i in range(self.p["count"])]
        score = sum(np.sign(mas[i] - mas[i + 1]) for i in range(len(mas) - 1))
        return score / (len(mas) - 1)


class AbsoluteMomentum(Strategy):
    name, category = "abs_momentum", "trend"
    theory = "Absolute (dual) momentum — Gary Antonacci (2014), Dual Momentum Investing"
    defaults = {"n": 540}
    space = {"n": (60, 1500, I)}

    def compute(self, df):
        return np.sign(df["close"].pct_change(self.p["n"]))


class KalmanTrend(Strategy):
    name, category = "kalman_trend", "trend"
    theory = "Local-linear-trend Kalman filter — R. E. Kalman (1960); Harvey (1989) structural models"
    defaults = {"q_level": 1e-5, "q_slope": 1e-7}
    space = {"q_level": (1e-7, 1e-3, F), "q_slope": (1e-9, 1e-5, F)}

    @property
    def warmup(self):
        return 60

    def compute(self, df):
        y = np.log(df["close"].to_numpy())
        r = np.nanvar(np.diff(y[: min(len(y), 200)])) if len(y) > 2 else 1e-4
        x = np.array([y[0], 0.0])
        P = np.eye(2)
        F_ = np.array([[1.0, 1.0], [0.0, 1.0]])
        Q = np.diag([self.p["q_level"], self.p["q_slope"]])
        out = np.zeros(len(y))
        for i in range(len(y)):
            x = F_ @ x
            P = F_ @ P @ F_.T + Q
            k = P[:, 0] / (P[0, 0] + r)
            x = x + k * (y[i] - x[0])
            P = P - np.outer(k, P[0])
            out[i] = x[1] / (np.sqrt(P[1, 1]) + 1e-12)
        return np.tanh(out / 3)


class MomentumCrashProtect(Strategy):
    name, category = "momentum_crash", "trend"
    theory = "Momentum with crash protection — Daniel & Moskowitz (2016), J. Financial Economics"
    defaults = {"n": 168, "vol_n": 72, "bear_n": 540}
    space = {"n": (40, 500, I), "vol_n": (24, 200, I), "bear_n": (200, 1500, I)}

    def compute(self, df):
        c = df["close"]
        vol = rolling_vol(c, self.p["vol_n"])
        mom = np.tanh(np.log(c / c.shift(self.p["n"])) / (vol * np.sqrt(self.p["n"])))
        bear = c < c.shift(self.p["bear_n"])
        vol_hi = vol > vol.rolling(500, min_periods=100).median() * 1.5
        return np.where(bear & vol_hi & (mom < 0), 0.0, mom)  # avoid shorting into rebounds


# ════════════════════════════════════════════════════════════════════════════
# MEAN REVERSION / CONTRARIAN
# ════════════════════════════════════════════════════════════════════════════

class BollingerMeanReversion(Strategy):
    name, category = "mean_reversion", "reversion"
    theory = "Bollinger band mean reversion — John Bollinger (2001)"
    defaults = {"window": 48, "entry_z": 2.0}
    space = {"window": (10, 200, I), "entry_z": (1.0, 3.0, F)}

    def compute(self, df):
        return (-zscore(df["close"], self.p["window"]) / self.p["entry_z"]).clip(-1, 1)


class RSIReversion(Strategy):
    name, category = "rsi_reversion", "reversion"
    theory = "Relative Strength Index overbought/oversold — J. Welles Wilder (1978)"
    defaults = {"n": 14, "band": 20.0}
    space = {"n": (5, 40, I), "band": (10.0, 30.0, F)}

    def compute(self, df):
        r = rsi(df["close"], self.p["n"])
        b = self.p["band"]
        return np.where(r < 50 - b, (50 - b - r) / (50 - b) + 0.5,
                        np.where(r > 50 + b, -(r - 50 - b) / (50 - b) - 0.5, 0.0))


class ConnorsRSI2(Strategy):
    name, category = "connors_rsi2", "reversion"
    theory = "RSI(2) pullback in an uptrend — Connors & Alvarez (2009), Short Term Trading Strategies That Work"
    defaults = {"n": 2, "entry": 10.0, "trend": 200, "exit_ma": 5}
    space = {"n": (2, 5, I), "entry": (3.0, 25.0, F), "trend": (50, 400, I), "exit_ma": (3, 15, I)}

    def compute(self, df):
        c = df["close"]
        r = rsi(c, self.p["n"])
        long_e = (r < self.p["entry"]) & (c > sma(c, self.p["trend"]))
        short_e = (r > 100 - self.p["entry"]) & (c < sma(c, self.p["trend"]))
        ma = sma(c, self.p["exit_ma"])
        return latch(long_e, c > ma, short_e, c < ma)


class Stochastic(Strategy):
    name, category = "stochastic", "reversion"
    theory = "Stochastic oscillator %K/%D — George Lane (1950s)"
    defaults = {"n": 14, "d": 3}
    space = {"n": (5, 50, I), "d": (2, 10, I)}

    def compute(self, df):
        n = self.p["n"]
        k = 100 * (df["close"] - df["low"].rolling(n).min()) / (
            df["high"].rolling(n).max() - df["low"].rolling(n).min() + 1e-12)
        d = sma(k, self.p["d"])
        return np.where(d < 20, 1.0, np.where(d > 80, -1.0, 0.0))


class WilliamsR(Strategy):
    name, category = "williams_r", "reversion"
    theory = "Williams %R — Larry Williams (1973), How I Made One Million Dollars"
    defaults = {"n": 14}
    space = {"n": (5, 60, I)}

    def compute(self, df):
        n = self.p["n"]
        hh, ll = df["high"].rolling(n).max(), df["low"].rolling(n).min()
        wr = -100 * (hh - df["close"]) / (hh - ll + 1e-12)
        return np.where(wr < -80, 1.0, np.where(wr > -20, -1.0, 0.0))


class CCIReversion(Strategy):
    name, category = "cci_reversion", "reversion"
    theory = "Commodity Channel Index — Donald Lambert (1980), Commodities magazine"
    defaults = {"n": 20, "level": 100.0}
    space = {"n": (10, 80, I), "level": (50.0, 250.0, F)}

    def compute(self, df):
        tp = (df["high"] + df["low"] + df["close"]) / 3
        n = self.p["n"]
        md = tp.rolling(n).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
        cci = (tp - sma(tp, n)) / (0.015 * md + 1e-12)
        return (-cci / (2 * self.p["level"])).clip(-1, 1)


class OUReversion(Strategy):
    name, category = "ou_reversion", "reversion"
    theory = "Ornstein-Uhlenbeck s-score — Uhlenbeck & Ornstein (1930); Avellaneda & Lee (2010)"
    defaults = {"window": 120, "entry": 1.25, "max_halflife": 40}
    space = {"window": (40, 400, I), "entry": (0.75, 2.5, F), "max_halflife": (5, 120, I)}

    def compute(self, df):
        x = np.log(df["close"])
        w = self.p["window"]
        xl = x.shift(1)
        cov = (x * xl).rolling(w).mean() - x.rolling(w).mean() * xl.rolling(w).mean()
        b = cov / (xl.rolling(w).var(ddof=0) + 1e-18)
        a = x.rolling(w).mean() - b * xl.rolling(w).mean()
        b_c = b.clip(1e-6, 0.9999)
        m = a / (1 - b_c)
        resid = (x - (a + b * xl)).rolling(w).std()
        sig_eq = resid / np.sqrt(1 - b_c ** 2)
        s = (x - m) / (sig_eq + 1e-12)
        halflife = -np.log(2) / np.log(b_c)
        ok = (b > 0) & (b < 1) & (halflife < self.p["max_halflife"])
        return np.where(ok, (-s / self.p["entry"]).clip(-1, 1), 0.0)


class InternalBarStrength(Strategy):
    name, category = "ibs", "reversion"
    theory = "Internal bar strength — Pagonidis (2013); documented in equity indices by Levy (1971)"
    defaults = {"smooth": 1, "lo": 0.2}
    space = {"smooth": (1, 5, I), "lo": (0.05, 0.4, F)}

    def compute(self, df):
        ibs = ((df["close"] - df["low"]) / (df["high"] - df["low"] + 1e-12)).rolling(self.p["smooth"]).mean()
        return np.where(ibs < self.p["lo"], 1.0, np.where(ibs > 1 - self.p["lo"], -1.0, 0.0))


class ShortTermReversal(Strategy):
    name, category = "st_reversal", "reversion"
    theory = "Short-term reversal — Jegadeesh (1990), J. Finance; Lehmann (1990), QJE"
    defaults = {"n": 6, "vol_n": 72}
    space = {"n": (1, 30, I), "vol_n": (24, 200, I)}

    def compute(self, df):
        c = df["close"]
        return -np.tanh(np.log(c / c.shift(self.p["n"])) / (rolling_vol(c, self.p["vol_n"]) * np.sqrt(self.p["n"])))


class LongTermReversal(Strategy):
    name, category = "lt_reversal", "reversion"
    theory = "Overreaction / long-term reversal — De Bondt & Thaler (1985), J. Finance"
    defaults = {"n": 1000, "vol_n": 200}
    space = {"n": (300, 2000, I), "vol_n": (72, 400, I)}

    def compute(self, df):
        c = df["close"]
        n = self.p["n"]
        return -np.tanh(np.log(c / c.shift(n)) / (rolling_vol(c, self.p["vol_n"]) * np.sqrt(n)))


class FisherTransform(Strategy):
    name, category = "fisher", "reversion"
    theory = "Fisher transform of price — John Ehlers (2002), Stocks & Commodities"
    defaults = {"n": 10, "level": 1.5}
    space = {"n": (5, 50, I), "level": (0.5, 3.0, F)}

    def compute(self, df):
        n = self.p["n"]
        mid = (df["high"] + df["low"]) / 2
        v = 2 * (mid - mid.rolling(n).min()) / (mid.rolling(n).max() - mid.rolling(n).min() + 1e-12) - 1
        v = ema(v.clip(-0.999, 0.999), 3).clip(-0.999, 0.999)
        fish = 0.5 * np.log((1 + v) / (1 - v))
        return (-fish / self.p["level"]).clip(-1, 1)


class MFIReversion(Strategy):
    name, category = "mfi_reversion", "reversion"
    theory = "Money Flow Index — Gene Quong & Avrum Soudack (1989)"
    defaults = {"n": 14}
    space = {"n": (5, 50, I)}

    def compute(self, df):
        tp = (df["high"] + df["low"] + df["close"]) / 3
        mf = tp * df["volume"]
        pos = mf.where(tp > tp.shift(1), 0.0).rolling(self.p["n"]).sum()
        neg = mf.where(tp < tp.shift(1), 0.0).rolling(self.p["n"]).sum()
        mfi = 100 - 100 / (1 + pos / (neg + 1e-12))
        return np.where(mfi < 20, 1.0, np.where(mfi > 80, -1.0, 0.0))


class VWAPReversion(Strategy):
    name, category = "vwap_reversion", "reversion"
    theory = "Reversion to VWAP — Berkowitz, Logue & Noser (1988) VWAP benchmark; execution literature"
    defaults = {"n": 48, "k": 2.0}
    space = {"n": (12, 200, I), "k": (1.0, 3.0, F)}

    def compute(self, df):
        n = self.p["n"]
        tp = (df["high"] + df["low"] + df["close"]) / 3
        vwap = (tp * df["volume"]).rolling(n).sum() / (df["volume"].rolling(n).sum() + 1e-12)
        dev = np.log(df["close"] / vwap)
        return (-dev / (self.p["k"] * dev.rolling(n * 2).std() + 1e-12)).clip(-1, 1)


class KeltnerReversion(Strategy):
    name, category = "keltner_reversion", "reversion"
    theory = "Keltner channel fade — Chester Keltner (1960)"
    defaults = {"n": 20, "mult": 2.0}
    space = {"n": (10, 80, I), "mult": (1.0, 3.5, F)}

    def compute(self, df):
        mid, a = ema(df["close"], self.p["n"]), atr(df, self.p["n"])
        return (-(df["close"] - mid) / (self.p["mult"] * a + 1e-12)).clip(-1, 1)


class HurstSwitch(Strategy):
    name, category = "hurst_switch", "statistical"
    theory = "Hurst exponent regime switch — H. E. Hurst (1951); Mandelbrot & Wallis (1969)"
    defaults = {"window": 200, "band": 0.05, "signal_n": 48}
    space = {"window": (100, 600, I), "band": (0.0, 0.15, F), "signal_n": (12, 200, I)}

    def compute(self, df):
        x = np.log(df["close"])
        lags = [2, 4, 8, 16]
        w = self.p["window"]
        sd = np.column_stack([x.diff(l).rolling(w).std().to_numpy() for l in lags])
        loglags = np.log(lags)
        lsd = np.log(sd + 1e-18)
        lm = loglags - loglags.mean()
        hurst = (lsd - lsd.mean(axis=1, keepdims=True)) @ lm / (lm @ lm)
        n = self.p["signal_n"]
        mom = np.sign(x - x.shift(n)).to_numpy()
        rev = (-zscore(x, n) / 2).clip(-1, 1).to_numpy()
        b = self.p["band"]
        return np.where(hurst > 0.5 + b, mom, np.where(hurst < 0.5 - b, rev, 0.0))


class VarianceRatio(Strategy):
    name, category = "variance_ratio", "statistical"
    theory = "Variance ratio test — Lo & MacKinlay (1988), Review of Financial Studies"
    defaults = {"window": 300, "q": 8, "band": 0.15}
    space = {"window": (100, 800, I), "q": (2, 24, I), "band": (0.0, 0.4, F)}

    def compute(self, df):
        x = np.log(df["close"])
        q, w = self.p["q"], self.p["window"]
        vr = x.diff(q).rolling(w).var() / (q * x.diff().rolling(w).var() + 1e-18)
        mom = np.sign(x - x.shift(q))
        b = self.p["band"]
        return np.where(vr > 1 + b, mom, np.where(vr < 1 - b, -mom, 0.0))


class AutocorrSwitch(Strategy):
    name, category = "autocorr", "statistical"
    theory = "Return autocorrelation exploitation — Lo (1991); Campbell, Lo & MacKinlay (1997)"
    defaults = {"window": 200, "n": 6}
    space = {"window": (60, 600, I), "n": (1, 24, I)}

    def compute(self, df):
        r = log_returns(df["close"]).rolling(self.p["n"]).sum()
        rho = r.rolling(self.p["window"]).corr(r.shift(self.p["n"]))
        return np.tanh(5 * rho) * np.sign(r)


class MaxEffect(Strategy):
    name, category = "max_effect", "reversion"
    theory = "Lottery demand / MAX effect — Bali, Cakici & Whitelaw (2011), J. Financial Economics"
    defaults = {"n": 42, "z_n": 500}
    space = {"n": (6, 200, I), "z_n": (100, 1500, I)}

    def compute(self, df):
        mx = log_returns(df["close"]).rolling(self.p["n"]).max()
        return -np.tanh(zscore(mx, self.p["z_n"]) / 2)


class CandlestickReversal(Strategy):
    name, category = "candlestick", "reversion"
    theory = "Engulfing & hammer candlestick patterns — Steve Nison (1991), Japanese Candlestick Charting"
    defaults = {"trend_n": 10, "hold": 6}
    space = {"trend_n": (3, 40, I), "hold": (1, 24, I)}

    def compute(self, df):
        o, h, lo, c = (df[k] for k in ("open", "high", "low", "close"))
        body = (c - o).abs()
        rng = h - lo + 1e-12
        down = c.shift(1) < c.shift(1 + self.p["trend_n"])
        up = c.shift(1) > c.shift(1 + self.p["trend_n"])
        bull_engulf = (c > o) & (o.shift(1) > c.shift(1)) & (c >= o.shift(1)) & (o <= c.shift(1))
        bear_engulf = (c < o) & (o.shift(1) < c.shift(1)) & (c <= o.shift(1)) & (o >= c.shift(1))
        hammer = (np.minimum(o, c) - lo > 2 * body) & (h - np.maximum(o, c) < body) & (body / rng < 0.35)
        star = (h - np.maximum(o, c) > 2 * body) & (np.minimum(o, c) - lo < body) & (body / rng < 0.35)
        bull = (down & (bull_engulf | hammer)).to_numpy()
        bear = (up & (bear_engulf | star)).to_numpy()
        return hold_for(bull | bear, np.where(bull, 1.0, -1.0), self.p["hold"])


# ════════════════════════════════════════════════════════════════════════════
# VOLATILITY
# ════════════════════════════════════════════════════════════════════════════

class NR7Breakout(Strategy):
    name, category = "nr7", "volatility"
    theory = "Narrow-range (NR7) volatility contraction — Toby Crabel (1990), Day Trading with Short Term Price Patterns"
    defaults = {"n": 7, "hold": 6}
    space = {"n": (4, 20, I), "hold": (1, 24, I)}

    def compute(self, df):
        rng = df["high"] - df["low"]
        nr = (rng == rng.rolling(self.p["n"]).min()).shift(1, fill_value=False)
        up = df["close"] > df["high"].shift(1)
        dn = df["close"] < df["low"].shift(1)
        ev = (nr & (up | dn)).to_numpy()
        return hold_for(ev, np.where(up, 1.0, -1.0), self.p["hold"])


class VolatilityBreakout(Strategy):
    name, category = "vol_breakout", "volatility"
    theory = "Volatility breakout (open ± k·range) — Larry Williams (1980s)"
    defaults = {"k": 0.6, "hold": 3}
    space = {"k": (0.2, 1.5, F), "hold": (1, 12, I)}

    def compute(self, df):
        prev_rng = (df["high"] - df["low"]).shift(1)
        up = df["close"] > df["open"] + self.p["k"] * prev_rng
        dn = df["close"] < df["open"] - self.p["k"] * prev_rng
        return hold_for((up | dn).to_numpy(), np.where(up, 1.0, -1.0), self.p["hold"])


class BollingerSqueeze(Strategy):
    name, category = "squeeze", "volatility"
    theory = "Bollinger squeeze / TTM squeeze — Bollinger (2001); John Carter (2005), Mastering the Trade"
    defaults = {"n": 20, "pct": 0.2, "hold": 12}
    space = {"n": (10, 80, I), "pct": (0.05, 0.4, F), "hold": (3, 48, I)}

    def compute(self, df):
        c, n = df["close"], self.p["n"]
        bw = c.rolling(n).std() / sma(c, n)
        squeezed = (bw.rolling(500, min_periods=100).rank(pct=True) < self.p["pct"]).shift(1, fill_value=False)
        up = c > sma(c, n) + 2 * c.rolling(n).std()
        dn = c < sma(c, n) - 2 * c.rolling(n).std()
        ev = (squeezed & (up | dn)).to_numpy()
        return hold_for(ev, np.where(up, 1.0, -1.0), self.p["hold"])


class VolManaged(Strategy):
    name, category = "vol_managed", "volatility"
    theory = "Volatility-managed exposure — Moreira & Muir (2017), J. Finance"
    defaults = {"n": 72, "ref": 1000}
    space = {"n": (12, 300, I), "ref": (200, 2000, I)}

    @property
    def warmup(self):
        return 120

    def compute(self, df):
        var = log_returns(df["close"]).rolling(self.p["n"]).var()
        return (var.rolling(self.p["ref"], min_periods=100).median() / (var + 1e-18)).clip(0, 1)


class ATRExpansionTrend(Strategy):
    name, category = "atr_expansion", "volatility"
    theory = "Volatility expansion confirms trend — Wilder ATR (1978); Kaufman (2013) Trading Systems & Methods"
    defaults = {"n": 14, "ref": 100, "trend": 50}
    space = {"n": (7, 50, I), "ref": (50, 400, I), "trend": (10, 200, I)}

    def compute(self, df):
        a = atr(df, self.p["n"])
        expanding = a > sma(a, self.p["ref"])
        return np.where(expanding, np.sign(df["close"] - ema(df["close"], self.p["trend"])), 0.0)


# ════════════════════════════════════════════════════════════════════════════
# VOLUME
# ════════════════════════════════════════════════════════════════════════════

class OBVTrend(Strategy):
    name, category = "obv", "volume"
    theory = "On-balance volume — Joseph Granville (1963), Granville's New Key to Stock Market Profits"
    defaults = {"fast": 20, "slow": 80}
    space = {"fast": (5, 60, I), "slow": (30, 300, I)}

    def compute(self, df):
        obv = (np.sign(df["close"].diff()).fillna(0) * df["volume"]).cumsum()
        return np.sign(ema(obv, self.p["fast"]) - ema(obv, self.p["slow"]))


class ChaikinMoneyFlow(Strategy):
    name, category = "cmf", "volume"
    theory = "Chaikin Money Flow — Marc Chaikin (1980s)"
    defaults = {"n": 20, "scale": 5.0}
    space = {"n": (10, 100, I), "scale": (1.0, 15.0, F)}

    def compute(self, df):
        mfm = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / (df["high"] - df["low"] + 1e-12)
        n = self.p["n"]
        cmf = (mfm * df["volume"]).rolling(n).sum() / (df["volume"].rolling(n).sum() + 1e-12)
        return np.tanh(self.p["scale"] * cmf)


class AccumulationDistribution(Strategy):
    name, category = "ad_line", "volume"
    theory = "Accumulation/Distribution line divergence — Marc Chaikin; Larry Williams (1970s)"
    defaults = {"n": 50}
    space = {"n": (10, 200, I)}

    def compute(self, df):
        mfm = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / (df["high"] - df["low"] + 1e-12)
        ad = (mfm * df["volume"]).cumsum()
        n = self.p["n"]
        ad_z = zscore(ad.diff(n), 300)
        px_z = zscore(np.log(df["close"]).diff(n), 300)
        return np.tanh((ad_z - px_z) / 2)


class ForceIndex(Strategy):
    name, category = "force_index", "volume"
    theory = "Force index — Alexander Elder (1993), Trading for a Living"
    defaults = {"n": 13}
    space = {"n": (2, 60, I)}

    def compute(self, df):
        fi = ema(df["close"].diff() * df["volume"], self.p["n"])
        return np.tanh(fi / (fi.abs().rolling(200, min_periods=20).mean() + 1e-12))


class VolumeBreakout(Strategy):
    name, category = "volume_breakout", "volume"
    theory = "Volume-confirmed breakout — Richard Wyckoff (1930s); Granville (1963)"
    defaults = {"n": 48, "vol_mult": 1.5, "exit": 24}
    space = {"n": (12, 200, I), "vol_mult": (1.0, 3.0, F), "exit": (6, 100, I)}

    def compute(self, df):
        c, v = df["close"], df["volume"]
        heavy = v > self.p["vol_mult"] * sma(v, self.p["n"])
        up = heavy & (c > df["high"].rolling(self.p["n"]).max().shift(1))
        dn = heavy & (c < df["low"].rolling(self.p["n"]).min().shift(1))
        x = self.p["exit"]
        return latch(up, c < df["low"].rolling(x).min().shift(1), dn, c > df["high"].rolling(x).max().shift(1))


class EaseOfMovement(Strategy):
    name, category = "ease_of_movement", "volume"
    theory = "Ease of Movement — Richard Arms (1990s)"
    defaults = {"n": 14}
    space = {"n": (5, 60, I)}

    def compute(self, df):
        mid = (df["high"] + df["low"]) / 2
        box = (df["volume"] / (df["volume"].rolling(200, min_periods=20).mean() + 1e-12)) / (df["high"] - df["low"] + 1e-12)
        eom = sma(mid.diff() / box, self.p["n"])
        return np.tanh(eom / (eom.abs().rolling(200, min_periods=20).mean() + 1e-12))


class PriceVolumeTrend(Strategy):
    name, category = "pvt", "volume"
    theory = "Price-volume trend — classic volume-weighted momentum (e.g. Achelis 1995, Technical Analysis A to Z)"
    defaults = {"n": 30}
    space = {"n": (5, 150, I)}

    def compute(self, df):
        pvt = (df["close"].pct_change().fillna(0) * df["volume"]).cumsum()
        return np.sign(pvt - ema(pvt, self.p["n"]))


class CapitalGainsOverhang(Strategy):
    name, category = "gains_overhang", "volume"
    theory = "Capital gains overhang / disposition effect — Grinblatt & Han (2005), J. Financial Economics"
    defaults = {"n": 500, "scale": 4.0}
    space = {"n": (100, 2000, I), "scale": (1.0, 10.0, F)}

    @property
    def warmup(self):
        return 100

    def compute(self, df):
        n = self.p["n"]
        ref = (df["close"] * df["volume"]).rolling(n, min_periods=100).sum() / (
            df["volume"].rolling(n, min_periods=100).sum() + 1e-12)
        return np.tanh(self.p["scale"] * (df["close"] - ref) / df["close"])


# ════════════════════════════════════════════════════════════════════════════
# CALENDAR / SEASONALITY (expanding-window, so strictly causal)
# ════════════════════════════════════════════════════════════════════════════

def _next_index(df: pd.DataFrame) -> pd.DatetimeIndex:
    """Timestamp of the bar following each bar (known in advance: time is deterministic)."""
    step = df.index.to_series().diff().median() if len(df) > 1 else pd.Timedelta(hours=1)
    return df.index + step


def _seasonal(df: pd.DataFrame, key: np.ndarray, key_next: np.ndarray, min_obs: int,
              shrink: float) -> np.ndarray:
    """Sign/strength of the historical mean return of the *next* bar's calendar bucket,
    learnt only from completed past bars (expanding window, strictly causal)."""
    r = log_returns(df["close"]).to_numpy()
    out = np.zeros(len(r))
    sums: dict[int, float] = {}
    sq: dict[int, float] = {}
    cnt: dict[int, int] = {}
    for i in range(1, len(r)):
        k = key[i]
        if not np.isnan(r[i]):
            sums[k] = sums.get(k, 0.0) + r[i]
            sq[k] = sq.get(k, 0.0) + r[i] ** 2
            cnt[k] = cnt.get(k, 0) + 1
        nxt = key_next[i]
        if cnt.get(nxt, 0) >= min_obs:
            m = sums[nxt] / cnt[nxt]
            sd = np.sqrt(max(sq[nxt] / cnt[nxt] - m * m, 1e-18))
            out[i] = np.tanh(m / (sd / np.sqrt(cnt[nxt])) / shrink)
    return out


class HourOfDay(Strategy):
    name, category = "hour_of_day", "calendar"
    theory = "Intraday seasonality in crypto — Eross, McGroarty, Urquhart & Wolfe (2019), Finance Research Letters"
    defaults = {"min_obs": 30, "shrink": 2.0}
    space = {"min_obs": (10, 100, I), "shrink": (1.0, 4.0, F)}

    @property
    def warmup(self):
        return 300

    def compute(self, df):
        return _seasonal(df, df.index.hour.to_numpy(), _next_index(df).hour.to_numpy(),
                         self.p["min_obs"], self.p["shrink"])


class DayOfWeek(Strategy):
    name, category = "day_of_week", "calendar"
    theory = "Day-of-week effect — French (1980), J. Financial Economics; in crypto: Caporale & Plastun (2019)"
    defaults = {"min_obs": 20, "shrink": 2.0}
    space = {"min_obs": (10, 100, I), "shrink": (1.0, 4.0, F)}

    @property
    def warmup(self):
        return 300

    def compute(self, df):
        return _seasonal(df, df.index.dayofweek.to_numpy(), _next_index(df).dayofweek.to_numpy(),
                         self.p["min_obs"], self.p["shrink"])


class TurnOfMonth(Strategy):
    name, category = "turn_of_month", "calendar"
    theory = "Turn-of-the-month effect — Ariel (1987), J. Financial Economics; Lakonishok & Smidt (1988)"
    defaults = {"before": 1, "after": 3}
    space = {"before": (0, 4, I), "after": (1, 6, I)}

    def compute(self, df):
        idx = _next_index(df)
        dim = idx.days_in_month.to_numpy()
        day = idx.day.to_numpy()
        return np.where((day > dim - self.p["before"]) | (day <= self.p["after"]), 1.0, 0.0)


class WeekendEffect(Strategy):
    name, category = "weekend", "calendar"
    theory = "Weekend effect — Cross (1973), Financial Analysts Journal; crypto weekend liquidity (Dorfleitner & Lung 2018)"
    defaults = {"side": -1.0}
    space = {"side": (-1.0, 1.0, F)}

    def compute(self, df):
        return np.where(_next_index(df).dayofweek.to_numpy() >= 5, self.p["side"], 0.0)


# ════════════════════════════════════════════════════════════════════════════
# STATISTICAL FORECASTING
# ════════════════════════════════════════════════════════════════════════════

class ARForecast(Strategy):
    name, category = "ar_forecast", "statistical"
    theory = "Autoregressive forecast — Box & Jenkins (1970), Time Series Analysis"
    defaults = {"window": 300, "lags": 3}
    space = {"window": (100, 1000, I), "lags": (1, 8, I)}

    def compute(self, df):
        r = log_returns(df["close"]).fillna(0).to_numpy()
        w, p = self.p["window"], self.p["lags"]
        out = np.zeros(len(r))
        for i in range(w + p, len(r)):
            y = r[i - w + 1:i + 1]
            X = np.column_stack([r[i - w + 1 - k:i + 1 - k] for k in range(1, p + 1)])
            if i % 6 == 0 or i == w + p:  # refit every 6 bars for speed
                beta, *_ = np.linalg.lstsq(np.column_stack([np.ones(w), X]), y, rcond=None)
                sd = y.std() + 1e-12
            f = beta[0] + np.dot(beta[1:], r[i:i - p:-1] if p > 1 else r[i:i + 1])
            out[i] = np.tanh(f / sd * 5)
        return out


class EMARegression(Strategy):
    name, category = "ema_slope", "statistical"
    theory = "Exponentially-weighted trend estimation — Holt (1957) linear exponential smoothing"
    defaults = {"alpha": 0.05, "beta": 0.02}
    space = {"alpha": (0.005, 0.3, F), "beta": (0.002, 0.2, F)}

    @property
    def warmup(self):
        return 60

    def compute(self, df):
        y = np.log(df["close"].to_numpy())
        lvl, tr = y[0], 0.0
        a, b = self.p["alpha"], self.p["beta"]
        out = np.zeros(len(y))
        for i in range(1, len(y)):
            prev = lvl
            lvl = a * y[i] + (1 - a) * (lvl + tr)
            tr = b * (lvl - prev) + (1 - b) * tr
            out[i] = tr
        sd = pd.Series(np.diff(y, prepend=y[0])).rolling(100, min_periods=20).std().to_numpy()
        return np.tanh(out / (sd * b + 1e-12))


class Entropy(Strategy):
    name, category = "entropy", "statistical"
    theory = "Market efficiency via Shannon entropy of returns — Shannon (1948); Risso (2008) applications"
    defaults = {"window": 100, "n": 24, "threshold": 0.985}
    space = {"window": (40, 400, I), "n": (6, 100, I), "threshold": (0.95, 0.999, F)}

    def compute(self, df):
        up = (log_returns(df["close"]) > 0).astype(float)
        p = up.rolling(self.p["window"]).mean().clip(1e-6, 1 - 1e-6)
        h = -(p * np.log2(p) + (1 - p) * np.log2(1 - p))
        mom = np.sign(df["close"] - df["close"].shift(self.p["n"]))
        return np.where(h < self.p["threshold"], mom, 0.0)  # low entropy = predictable drift


class PivotPoints(Strategy):
    name, category = "pivots", "reversion"
    theory = "Floor-trader pivot support/resistance — classic pit trading method (e.g. Person 2004)"
    defaults = {"n": 6}
    space = {"n": (3, 42, I)}

    def compute(self, df):
        n = self.p["n"]
        h, lo, c = df["high"].rolling(n).max().shift(1), df["low"].rolling(n).min().shift(1), df["close"].shift(n)
        pivot = (h + lo + c) / 3
        r1, s1 = 2 * pivot - lo, 2 * pivot - h
        px = df["close"]
        return np.where(px < s1, 1.0, np.where(px > r1, -1.0, 0.0))


ALL_STRATEGIES: tuple[type[Strategy], ...] = tuple(
    cls for cls in list(globals().values())
    if isinstance(cls, type) and issubclass(cls, Strategy) and cls is not Strategy
)
REGISTRY: dict[str, type[Strategy]] = {cls.name: cls for cls in ALL_STRATEGIES}


def build_strategy(spec: str | dict) -> Strategy:
    if isinstance(spec, str):
        spec = {"name": spec}
    try:
        cls = REGISTRY[spec["name"]]
    except KeyError:
        raise ValueError(f"Unknown strategy {spec['name']!r}; available: {sorted(REGISTRY)}") from None
    return cls(**spec.get("params", {}))


def build_strategies(specs: list) -> list[Strategy]:
    return [build_strategy(s) for s in specs]
