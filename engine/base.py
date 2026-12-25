from collections import deque
from itertools import groupby, islice
from math import isfinite
import pandas as pd

LOW_LOOKBACK_WEEKS = 25  # 상승 판정에서 최근 확정 저점의 발생 범위

HIGH_LOOKBACK_WEEKS = 25  # 하락 판정에서 최근 확정 고점의 발생 범위

PIVOT_LEFT_WEEKS = 2  # 고점·저점 후보 앞쪽 비교 주 수

PIVOT_RIGHT_WEEKS = 2  # 후보 뒤쪽 확인 주 수. 확인 주 이후부터 주문 가능

PRICE_SWING_MULTIPLIER = 1.0  # 직전 고점·저점의 가격차에 적용할 배수

USE_LOW_INTERVAL_FALLBACK = True  # 가격 주문 미체결 시 최근 두 저점 간격을 한 번 더 적용

def weekly_bars(daily, end):
    prices = daily.loc[:end].sort_index()
    periods = prices.index.to_period("W-FRI")
    prices = prices.assign(session=prices.index)
    return (prices.groupby(periods)
            .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                 close=("close", "last"), session=("session", "last"))
            .loc[lambda bars: bars.index.end_time.normalize() <= end]
            .set_index("session"))

def confirm_pivots(bars, i, highs, lows, *, left_bars=None, right_bars=None):
    left_bars = PIVOT_LEFT_WEEKS if left_bars is None else left_bars
    right_bars = PIVOT_RIGHT_WEEKS if right_bars is None else right_bars
    pivot = i - right_bars
    left = pivot - left_bars
    if left < 0:
        return
    for field, points, extreme in (("high", highs, max), ("low", lows, min)):
        window = [getattr(bar, field) for bar in bars[left:i + 1]]
        price = window[left_bars]
        if price == extreme(window) and window.count(price) == 1:
            points.appendleft((pivot, price))

def regime(i, highs, lows, previous, *, low_lookback=None, high_lookback=None,
           compare_prior_lows=False, all_swings=None):
    low_lookback = LOW_LOOKBACK_WEEKS if low_lookback is None else low_lookback
    high_lookback = HIGH_LOOKBACK_WEEKS if high_lookback is None else high_lookback
    if len(highs) < 2 or not lows:
        return "횡보"
    if all_swings is not None and min(len(highs), len(lows)) <= all_swings:
        return "횡보"
    matches = any if all_swings is None else all
    high_i, high = highs[0]
    low_i, low = lows[0]
    previous_highs = [price for _, price in highs[1:]]
    up = (i - low_i < low_lookback
          and matches(low > price for _, price in lows[1:])
          and matches(high > price for price in previous_highs))
    down_low_references = (price for _, price in lows[1:]) if compare_prior_lows else previous_highs
    down = (i - high_i < high_lookback
            and matches(high < price for price in previous_highs)
            and matches(low < price for price in down_low_references))
    if up and down:
        return previous
    return "상승" if up else "하락" if down else "횡보"

def entry_order(direction, highs, lows, *, swing_multiplier=None, use_low_interval_fallback=None):
    if swing_multiplier is None:
        swing_multiplier = PRICE_SWING_MULTIPLIER
    if use_low_interval_fallback is None:
        use_low_interval_fallback = USE_LOW_INTERVAL_FALLBACK
    if not highs or not lows:
        return None
    high_i, high = highs[0]
    low_i, low = lows[0]
    prior_high = next((price for index, price in highs if index < high_i), None)
    prior_low = next((price for index, price in lows if index < high_i), None)
    if direction == "상승":
        level = high - (prior_high - prior_low) * swing_multiplier if (
            prior_high is not None and prior_low is not None and prior_high > prior_low
        ) else None
    else:
        before_low = next((price for index, price in lows if index < low_i), None)
        high_before_low = next((price for index, price in highs if index < low_i), None)
        level = low + (high_before_low - before_low) * swing_multiplier if (
            high_before_low is not None and before_low is not None and high_before_low > before_low
        ) else None
    target = 2 * low_i - lows[1][0] if use_low_interval_fallback and len(lows) > 1 else None
    return level if level is not None and level > 0 else None, target

def limit_fill(bar, level, buy):
    if level is None:
        return None
    if buy and bar.low <= level:
        return min(bar.open, level)
    if not buy and bar.high >= level:
        return max(bar.open, level)
    return None

def bullish_return_totals(bars, sessions):
    returns = ((bars.close - bars.open) / bars.open * 100).where(bars.close > bars.open, 0.0)
    return returns.rolling(sessions).sum().to_numpy()

def entry_atr(bars, periods):
    # mixt_w1 also uses this module's weekly aggregation.
    if __package__:
        from .mixt_w1 import wilder_average
    else:
        from mixt_w1 import wilder_average

    previous_close = bars.close.shift()
    true_range = pd.concat([bars.high - bars.low, (bars.high - previous_close).abs(),
                            (bars.low - previous_close).abs()], axis=1).max(axis=1)
    return wilder_average(true_range, periods).shift().tolist()

def atr_stop_price(account, atr, multiplier, *, cap_short_loss=False):
    if account.position is None:
        return None
    entry_i, _, entry_price, _ = account.position
    distance = multiplier * atr[entry_i]
    if not isfinite(distance) or distance <= 0:
        return None
    stop = entry_price + distance if account.short else entry_price - distance
    if cap_short_loss and account.short:
        stop = min(stop, 2 * entry_price)
    return stop

def apply_atr_stop(account, atr, multiplier, i, bar, actions, *, cap_short_loss=False):
    stop = atr_stop_price(account, atr, multiplier, cap_short_loss=cap_short_loss)
    if stop is None:
        return False
    if account.short and bar.high >= stop:
        price = max(bar.open, stop)
    elif not account.short and bar.low <= stop:
        price = min(bar.open, stop)
    else:
        return False
    reason = f"{multiplier:g}N 손절"
    day = getattr(bar, "open_date", bar.Index) if price == bar.open else bar.Index
    observed = ("시가", bar.open) if price == bar.open else (
        ("고가", bar.high) if account.short else ("저가", bar.low))
    account.note_signal(day, reason, ("손절가", stop), observed)
    account.record(i, day, price, reason)
    actions.append(reason)
    return True

class Account:
    def __init__(self, short=False, track_signals=False):
        self.short = short
        self.capital = 1.0
        self.position = None
        self.trades = []
        self.values = []
        self.signal_points = {} if track_signals else None

    def note_signal(self, day, reason, reference, observed):
        if self.signal_points is not None:
            self.signal_points[day, reason] = reference, observed

    def enter(self, i, day, price, reason):
        self.position = i, day, price, reason

    def equity(self, price):
        if self.position is None:
            return self.capital
        ratio = price / self.position[2]
        return self.capital * (max(0, 2 - ratio) if self.short else ratio)

    def record(self, i, day, price, reason, closed=True):
        entry_i, entry_day, entry_price, entry_reason = self.position
        equity = self.equity(price)
        self.trades.append(("공매도" if self.short else "매수", entry_day, day, i - entry_i + 1,
                            entry_price, price, equity / self.capital - 1, entry_reason, reason,
                            "청산" if closed else "보유 중"))
        if closed:
            self.capital, self.position = equity, None
