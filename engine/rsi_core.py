from collections import deque
from itertools import groupby, islice
from math import isfinite
import pandas as pd

START_DATE = "1995-01-01"  # 이 날짜부터 거래를 평가. 이전 데이터는 RSI 계산에 사용

RSI_WEEKS = 14  # Wilder RSI 계산 기간(주)

def weekly_rsi(daily, end, rsi_weeks=None):
    rsi_weeks = RSI_WEEKS if rsi_weeks is None else rsi_weeks
    periods = daily.index.to_period("W-FRI")
    last_session = ~periods.duplicated(keep="last")
    close = daily.loc[last_session & (periods.end_time.normalize() <= end), "close"]
    return wilder_rsi_frame(close, rsi_weeks)

def wilder_rsi_frame(close, periods):
    changes = close.diff().iloc[1:]

    def wilder(values):
        values = values.copy()
        if len(values) >= periods:
            values.iloc[periods - 1] = values.iloc[:periods].mean()
        values.iloc[:periods - 1] = float("nan")
        return values.ewm(alpha=1 / periods, adjust=False).mean()

    gain, loss = wilder(changes.clip(lower=0)), wilder(-changes.clip(upper=0))
    rsi = (100 * gain / (gain + loss)).mask((gain == 0) & (loss == 0), 50)
    return pd.DataFrame({"close": close, "rsi": rsi})

def simulate(weekly, start, *, settings=None, final_reason="마지막 주 종가 평가",
             first_entry_reason="첫 유효 RSI 주 매수"):
    if settings is None:
        raise ValueError("Missing RSI settings")
    history, trades = [], []
    capital = 1.0
    position = None
    cash_reason = None
    trend_run = weak_run = strong_run = 0
    trend_armed = weak_position = overbought_reentry_position = False
    pullback_at = None
    for i, (day, close, rsi) in enumerate(weekly.dropna().itertuples(name=None)):
        strong_run = strong_run + 1 if rsi >= settings["OVERBOUGHT_HOLD_LEVEL"] else 0
        if rsi >= settings["TREND_LEVEL"]:
            trend_run += 1
            if trend_run >= settings["TREND_MIN_WEEKS"]:
                trend_armed = True
        else:
            trend_run = 0
        recovered = weak_run >= settings["WEAK_MIN_WEEKS"] and rsi >= settings["WEAK_RECOVERY"]
        weak_run = weak_run + 1 if rsi < settings["WEAK_RECOVERY"] else 0
        trend_break = trend_armed and rsi <= settings["TREND_SELL"]
        if trend_break:
            trend_armed = False
        if day < start:
            continue
        first = not history
        action = ""
        if position is not None:
            if rsi >= settings["OVERBOUGHT_SELL"] and strong_run < settings["OVERBOUGHT_HOLD_WEEKS"]:
                cash_reason, action = "overbought", "과매수 매도"
                pullback_at = None
            elif overbought_reentry_position and rsi <= settings["OVERBOUGHT_REBUY_EXIT"]:
                cash_reason, action = "overbought_rebuy_exit", "과매수 후 재매수 청산"
            elif weak_position and recovered:
                cash_reason, action = "weak", "장기 약세 후 회복 매도"
            elif trend_break:
                cash_reason, action = "trend", "상승 유지 후 이탈 매도"
            if action:
                entry_i, entry_day, entry_price, entry_reason = position
                result = close / entry_price - 1
                capital *= 1 + result
                trades.append(("매수", entry_day, day, i - entry_i + 1, entry_price, close,
                               result, entry_reason, action, "청산"))
                position = None
        else:
            if cash_reason == "overbought":
                if pullback_at is None and rsi <= settings["STRONG_PULLBACK"]:
                    pullback_at = i
                if rsi <= settings["OVERBOUGHT_REBUY"]:
                    action = "과매수 매도 후 조정 매수"
                elif pullback_at is not None and i - pullback_at == settings["STRONG_WAIT_WEEKS"] and rsi >= settings["STRONG_REBUY"]:
                    action = "지속 강세 재매수"
            elif cash_reason == "overbought_rebuy_exit" and rsi >= settings["OVERBOUGHT_EXIT_RECOVERY_BUY"]:
                action = "과매수 후 청산 기준 회복 매수"
            elif cash_reason == "trend":
                if rsi <= settings["TREND_REBUY_AT_OR_BELOW"]:
                    action = "상승 이탈 후 조정 매수"
                elif rsi >= settings["TREND_LEVEL"]:
                    action = "상승 기준 회복 매수"
            elif cash_reason == "weak" and rsi < settings["WEAK_REBUY_BELOW"]:
                action = "약세 구간 재매수"
            if not action and rsi <= settings["OVERSOLD_BUY"]:
                action = "과매도 매수"
            if not action and first and settings["BUY_FIRST_RSI_WEEK"]:
                action = first_entry_reason
            if action:
                weak_position = rsi <= settings["OVERSOLD_BUY"] and cash_reason != "weak"
                overbought_reentry_position = cash_reason == "overbought"
                position = i, day, close, action
                cash_reason = None
        equity = capital * close / position[2] if position else capital
        history.append((day, close, rsi, trend_run, weak_run, strong_run, action,
                        "매수" if position else "현금", equity))
    if position:
        entry_i, entry_day, entry_price, entry_reason = position
        day, close, *_ = history[-1]
        trades.append(("매수", entry_day, day, i - entry_i + 1, entry_price, close,
                       close / entry_price - 1, entry_reason, final_reason, "보유 중"))
    return history, trades
