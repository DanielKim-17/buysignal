from collections import deque
from itertools import groupby, islice
from math import isfinite
import pandas as pd

from . import rsi_core as rsi

def market_frame(prices, end, periods, *, daily=False):
    data = prices.loc[:end].sort_index()
    if daily:
        return rsi.wilder_rsi_frame(data.close, periods)
    return rsi.weekly_rsi(data, end, periods)

def usable(prices):
    return not prices.empty and prices.close.map(isfinite).all() and prices.close.gt(0).all()

def run_strategy(frame, start, settings, side, *, daily=False):
    unit = "거래일" if daily else "주"
    final_reason = f"마지막 {unit} 종가 평가"
    history, trades = rsi.simulate(frame, start, settings=settings, final_reason=final_reason,
                                   first_entry_reason=f"첫 유효 RSI {unit} 매수")
    if side == "sell":
        signals = ((row[0], row[1], row[6]) for row in history)
        values, trades = rsi.simulate_short(signals, trades, final_reason)
    else:
        values = [row[-1] for row in history]

    # Include RSI warm-up periods as cash so candidates share one benchmark window.
    dates = frame.loc[start:].index
    padding = len(dates) - len(history)
    return dates, [1.0] * padding + values, trades, history
