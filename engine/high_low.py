from collections import deque
from itertools import groupby, islice
from math import isfinite
import pandas as pd

from . import base

class Market:
    def __init__(self, range_half_width, breakout_wait):
        self.breakout_wait = breakout_wait
        if not isfinite(range_half_width) or range_half_width <= -100:
            raise ValueError("RANGE_HALF_WIDTH는 -100보다 큰 유한한 퍼센트 값이어야 합니다.")
        self.range_factor = 1 + range_half_width / 100
        self.name = "미판정"
        self.bounds = None
        self.recheck = None

    def update(self, i, bar, up, down, *, unit="주"):
        if (self.name == "상승" and up) or (self.name == "하락" and down):
            return "기존 추세 조건 유지"
        if self.bounds is not None:
            low, high = self.bounds
            if self.recheck is None:
                if low <= bar.low and bar.high <= high:
                    return "기존 횡보 범위 유지"
                self.recheck = i + self.breakout_wait
            if i < self.recheck:
                self.name = "판정보류"
                return f"횡보 돌파 · 재판정까지 {self.recheck - i}{unit}"
            self.recheck = None
            if low <= bar.close <= high:
                self.name = "횡보"
                return "재판정 종가가 기존 횡보 범위로 복귀"
            self.bounds = None
            reason = "재판정 종가가 기존 횡보 범위 밖"
        else:
            low, high = bar.range_low, bar.range_high
            if pd.notna(low) and pd.notna(high):
                self.name = "횡보"
                self.bounds = low * self.range_factor, high * self.range_factor
                return "최근 거래일 최저가·최고가를 조정해 횡보 범위 설정"
            reason = "횡보 범위 계산에 필요한 가격 데이터 부족"

        self.name = "상승" if up and not down else "하락" if down and not up else "미판정"
        return reason

def trade_swing_order(account, order, atr, stop_multiplier, i, bar, actions):
    entering = account.position is None
    buying = entering != account.short
    level, target = order or (None, None)
    price = base.limit_fill(bar, level, buy=buying)
    if not entering:
        # 시가 체결을 먼저 처리하고, 장중 순서를 알 수 없으면 손절을 우선합니다.
        if (price is None or price != bar.open) and base.apply_atr_stop(
            account, atr, stop_multiplier, i, bar, actions, cap_short_loss=account.short
        ):
            return
    elif account.capital <= 0 or not isfinite(atr[i]) or atr[i] <= 0:
        return

    side = ("공매도" if entering else "환매수") if account.short else ("매수" if buying else "매도")
    reason = f"가격차 {side}"
    if price is None and target == i:
        price, reason = bar.close, f"저점간격 {side}"
        account.note_signal(bar.Index, reason, ("예정 봉 종료일", bar.Index), ("봉 종료일", bar.Index))
    elif price is not None:
        observed = ("시가", bar.open) if price == bar.open else (
            ("저가", bar.low) if buying else ("고가", bar.high))
        account.note_signal(bar.Index, reason, ("지정가", level), observed)
    if price is not None:
        if entering:
            account.enter(i, bar.Index, price, reason)
        else:
            account.record(i, bar.Index, price, reason)
        actions.append(reason)

def simulate_regimes(frame, start, *, pivots, lookbacks, compare_swings, range_half_width, breakout_wait,
                     n_periods, stop_multiplier, buy_delay=0, sell_delay=0, compare_swings_mode="OR",
                     daily_details=False, swing_orders=None, rally_exit=None, short=False, track_signals=False):
    if type(compare_swings) is not int or compare_swings < 1 or compare_swings_mode not in ("OR", "AND"):
        raise ValueError('COMPARE_SWINGS는 양의 정수, COMPARE_SWINGS_MODE는 "OR" 또는 "AND"여야 합니다.')
    if any(type(delay) is not int or delay < 0 for delay in (buy_delay, sell_delay)):
        raise ValueError("BUY_DELAY와 SELL_DELAY는 0 이상의 정수여야 합니다.")
    if type(n_periods) is not int or n_periods < 1 or not isfinite(stop_multiplier) or stop_multiplier <= 0:
        raise ValueError("N 계산 기간은 양의 정수, 손절 배수는 양수여야 합니다.")
    bars = list(frame.itertuples())
    atr = base.entry_atr(frame, n_periods)
    if rally_exit is not None:
        rally_sessions, rally_pct = rally_exit
        if short:
            down_returns = ((frame.open - frame.close) / frame.open * 100).clip(lower=0)
            rally_totals = down_returns.rolling(rally_sessions).sum().to_numpy()
        else:
            rally_totals = base.bullish_return_totals(frame, rally_sessions)
    highs, lows = deque(), deque()
    market = Market(range_half_width, breakout_wait)
    account = base.Account(short=short, track_signals=track_signals)
    history = []
    order = None
    buy_swing = sell_swing = (False, False)
    if swing_orders is not None:
        multiplier, buy_swing, sell_swing = swing_orders
    entry_regime, exit_regime = ("하락", "상승") if short else ("상승", "하락")
    entry_side, exit_side = ("공매도", "환매수") if short else ("매수", "매도")
    entry_swing, exit_swing = (sell_swing, buy_swing) if short else (buy_swing, sell_swing)
    entry_delay, exit_delay = (sell_delay, buy_delay) if short else (buy_delay, sell_delay)
    left, right = pivots
    low_lookback, high_lookback = lookbacks
    previous_regime = None
    regime_age = 0
    settings = dict(low_lookback=low_lookback, high_lookback=high_lookback, compare_prior_lows=True,
                    all_swings=compare_swings if compare_swings_mode == "AND" else None)
    for i, bar in enumerate(bars):
        # 종가로 확정한 국면은 다음 봉 시초가부터 적용합니다.
        regime = market.name
        regime_age = regime_age + 1 if regime == previous_regime else 0
        previous_regime = regime
        active = bar.open_date >= start
        if active:
            actions = []
            was_open = account.position is not None
            if any(exit_swing if was_open else entry_swing):
                trade_swing_order(account, order, atr, stop_multiplier, i, bar, actions)
            elif account.position is not None:
                if regime == exit_regime and regime_age >= exit_delay:
                    reason = f"{exit_regime} 국면 시초가 {exit_side}"
                    account.note_signal(bar.open_date, reason, ("최소 지연(봉)", exit_delay), ("경과(봉)", regime_age))
                    account.record(i, bar.open_date, bar.open, reason)
                    actions.append(reason)
                else:
                    base.apply_atr_stop(account, atr, stop_multiplier, i, bar, actions, cap_short_loss=short)
            elif (regime == entry_regime and regime_age >= entry_delay and account.capital > 0
                  and isfinite(atr[i]) and atr[i] > 0):
                reason = f"{entry_regime} 국면 시초가 {entry_side}"
                account.note_signal(bar.open_date, reason, ("최소 지연(봉)", entry_delay), ("경과(봉)", regime_age))
                account.enter(i, bar.open_date, bar.open, reason)
                actions.append(reason)
            if rally_exit is not None and was_open and account.position and rally_totals[i] >= rally_pct:
                reason = "급락 조건 충족일 종가 환매수" if short else "급등 조건 충족일 종가 매도"
                account.note_signal(bar.Index, reason, ("등락률 합계(%)", rally_pct),
                                    ("등락률 합계(%)", rally_totals[i]))
                account.record(i, bar.Index, bar.close, reason)
                actions.append(reason)
            account.values.append(account.equity(bar.close))
            history.append((bar.open_date, bar.Index, bar.open, bar.high, bar.low, bar.close,
                            regime, " / ".join(actions), f"{entry_side} 보유" if account.position else "현금"))

        base.confirm_pivots(bars, i, highs, lows, left_bars=left, right_bars=right)
        recent_highs = list(islice(highs, compare_swings + 1))
        recent_lows = list(islice(lows, compare_swings + 1))
        up = base.regime(i, recent_highs, recent_lows, "상승", **settings) == "상승"
        down = base.regime(i, recent_highs, recent_lows, "하락", **settings) == "하락"
        decision = market.update(i, bar, up, down, unit="거래일" if daily_details else "주")
        order = None
        holding = account.position is not None
        price_enabled, interval_enabled = exit_swing if holding else entry_swing
        if (price_enabled or interval_enabled) and market.name == (exit_regime if holding else entry_regime):
            levels = base.entry_order(market.name, highs, lows, swing_multiplier=multiplier,
                                      use_low_interval_fallback=interval_enabled)
            if levels is not None:
                level, target = levels
                order = (level if price_enabled else None, target)
        if active and daily_details:
            high_prices = [price for _, price in recent_highs]
            low_prices = [price for _, price in recent_lows]
            high_prices += [None] * (compare_swings + 1 - len(high_prices))
            low_prices += [None] * (compare_swings + 1 - len(low_prices))
            history[-1] += (
                market.name, decision, *high_prices, *low_prices,
                "충족" if up else "미충족", "충족" if down else "미충족",
                bar.range_low if pd.notna(bar.range_low) else None,
                bar.range_high if pd.notna(bar.range_high) else None,
                *(market.bounds or (None, None)),
            )

    if account.position is not None:
        account.record(i, bar.Index, bar.close, "마지막 봉 종가 평가", closed=False)
    if track_signals and history:
        next_age = regime_age + 1 if market.name == regime else 0
        account.latest_conditions = {
            "regime": market.name,
            "target_regime": exit_regime if holding else entry_regime,
            "action": exit_side if holding else entry_side,
            "next_age": next_age,
            "delay": exit_delay if holding else entry_delay,
            "swing": (price_enabled, interval_enabled),
            "order": order,
            "index": i,
            "close": bar.close,
            "stop": base.atr_stop_price(account, atr, stop_multiplier, cap_short_loss=short),
            "rally_target": rally_pct if rally_exit is not None and holding else None,
            "rally_value": rally_totals[i] if rally_exit is not None and holding else None,
            "can_enter": account.capital > 0,
        }
    return history, account
START_DATE = "1995-01-01"

RANGE_SESSIONS = 25  # 최고가·최저가를 계산할 거래일 수

def daily_bars(daily, end, range_sessions=None):
    if range_sessions is None:
        range_sessions = RANGE_SESSIONS
    daily = daily.loc[:end].sort_index()
    return daily.assign(
        open_date=daily.index,
        range_low=daily.low.rolling(range_sessions).min(),
        range_high=daily.high.rolling(range_sessions).max(),
    )

def swing_order_settings(settings=None):
    settings = settings or globals()
    switches = tuple(settings[name] for name in
                     ("BUY_PRICE_SWING", "BUY_INTERVAL", "SELL_PRICE_SWING", "SELL_INTERVAL"))
    if any(value not in ("Y", "N") for value in switches):
        raise ValueError('가격차·기간차 설정은 "Y" 또는 "N"이어야 합니다.')
    enabled = tuple(value == "Y" for value in switches)
    return settings["PRICE_SWING_MULTIPLIER"], enabled[:2], enabled[2:]

def simulate(frame, start, *, settings=None, daily_details=True, short=False, track_signals=False):
    settings = settings or globals()
    return simulate_regimes(
        frame, start, pivots=(settings["PIVOT_LEFT_SESSIONS"], settings["PIVOT_RIGHT_SESSIONS"]),
        lookbacks=(settings["LOW_LOOKBACK_SESSIONS"], settings["HIGH_LOOKBACK_SESSIONS"]),
        compare_swings=settings["COMPARE_SWINGS"], compare_swings_mode=settings["COMPARE_SWINGS_MODE"],
        range_half_width=settings["RANGE_HALF_WIDTH"],
        n_periods=settings["N_PERIODS"], stop_multiplier=settings["STOP_MULTIPLIER"],
        breakout_wait=settings["BREAKOUT_WAIT_SESSIONS"], daily_details=daily_details,
        buy_delay=settings["BUY_DELAY"], sell_delay=settings["SELL_DELAY"],
        swing_orders=swing_order_settings(settings),
        rally_exit=(settings["RALLY_SESSIONS"], settings["RALLY_PCT"]),
        short=short,
        track_signals=track_signals,
    )
