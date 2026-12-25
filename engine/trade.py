from dataclasses import dataclass, replace
import pandas as pd
from . import high_low, weekly as high_low_weekly2, rsi, ma as ma_optimize

ASSET_ORDER = ['NASDAQ100', 'SP500', 'PALLADIUM', 'GOLD', 'RUSSELL2000', 'COPPER', 'SOYBEAN', 'PLATINUM', 'WHEAT', 'HANGSENG', 'CORN', 'EURO50', 'BRENT']
HIGHLIGHT_STRATEGIES = {'NASDAQ100': (('RSI주간', 'RSI일간', 'MA일간'),), 'SP500': (('HL주간', 'RSI일간'),), 'PALLADIUM': (('RSI주간', 'RSI일간'),), 'GOLD': (('RSI주간', 'RSI일간', 'MA일간'),), 'RUSSELL2000': (('RSI주간', 'RSI일간', 'MA일간'),), 'COPPER': (('HL주간', 'HL일간'),), 'SOYBEAN': (('RSI주간', 'HL일간'),), 'PLATINUM': (('RSI주간', 'RSI일간'),), 'WHEAT': (('RSI주간', 'HL일간'),), 'HANGSENG': (('RSI주간', 'RSI일간', 'MA일간'),), 'CORN': (('HL주간', 'RSI일간'),), 'EURO50': (('RSI주간',),), 'BRENT': (('RSI주간', 'HL일간'),)}
STRATEGIES = (('high_low_weekly', 'high-low 주간', True, False, None), ('rsi_weekly', 'RSI 주간', True, True, None), ('high_low_daily', 'high-low 일간', False, False, None), ('rsi_daily', 'RSI 일간', False, True, None))
SIDES = ("buy",)

DATA_START_DATE = "2021-12-01"   # None이면 저장된 최초 데이터부터 조회

SIGNAL_START_DATE = "2025-05-01"  # 마지막 평가 봉이 이 날짜보다 이르면 보류. None이면 날짜 제한 없음

HIGHLIGHT_LABELS = {
    "high_low_weekly": "HL주간",
    "rsi_weekly": "RSI주간",
    "high_low_daily": "HL일간",
    "rsi_daily": "RSI일간",
    "ma_daily": "MA일간",
}

DISPLAY_STRATEGIES = ("rsi_weekly", "high_low_weekly", "rsi_daily", "high_low_daily", "ma_daily")

SIDE_NAMES = {"buy": "롱", "sell": "공매도"}

RSI_RULES = {
    "과매수 매도": ("OVERBOUGHT_SELL", "≥"),
    "과매수 후 재매수 청산": ("OVERBOUGHT_REBUY_EXIT", "≤"),
    "장기 약세 후 회복 매도": ("WEAK_RECOVERY", "≥"),
    "상승 유지 후 이탈 매도": ("TREND_SELL", "≤"),
    "과매수 매도 후 조정 매수": ("OVERBOUGHT_REBUY", "≤"),
    "지속 강세 재매수": ("STRONG_REBUY", "≥"),
    "과매수 후 청산 기준 회복 매수": ("OVERBOUGHT_EXIT_RECOVERY_BUY", "≥"),
    "상승 이탈 후 조정 매수": ("TREND_REBUY_AT_OR_BELOW", "≤"),
    "상승 기준 회복 매수": ("TREND_LEVEL", "≥"),
    "약세 구간 재매수": ("WEAK_REBUY_BELOW", "<"),
    "과매도 매수": ("OVERSOLD_BUY", "≤"),
}

@dataclass(frozen=True)
class Event:
    day: pd.Timestamp
    order: str
    price: float
    reason: str
    reference: tuple | None = None
    observed: tuple | None = None

@dataclass(frozen=True)
class SideResult:
    day: pd.Timestamp | None
    events: tuple[Event, ...]
    position: str
    open_entry: Event | None = None
    pending: str = ""
    opposite: str = ""
    last_exit: Event | None = None

def rsi_signal_points(history, settings):
    points = {}
    for day, _, strength, *_, reason, _, _ in history:
        if reason:
            rule = RSI_RULES.get(reason)
            reference = (f"RSI {rule[1]}", settings[rule[0]]) if rule else None
            points[day, reason] = reference, ("RSI", strength)
    return points

def latest_events(trades, first, last, side, signal_points=None):
    points = signal_points or {}
    events = []
    entry_order, exit_order = ("Buy", "Sell") if side == "buy" else ("Sell", "Buy")
    position = "현금"
    open_entry = None
    last_exit = None
    for _, entry, exit_day, _, entry_price, exit_price, _, entry_reason, exit_reason, status in trades:
        entry_event = Event(entry, entry_order, entry_price, entry_reason,
                            *points.get((entry, entry_reason), (None, None)))
        if first <= entry <= last:
            events.append(entry_event)
        if status == "청산" and exit_day <= last:
            last_exit = Event(exit_day, exit_order, exit_price, exit_reason)
        if status == "청산" and first <= exit_day <= last:
            trigger = points.get((exit_day, exit_reason), (None, None))
            if exit_reason == "공매도 자본 소진":
                trigger = ("자본 소진 가격", 2 * entry_price), ("종가", exit_price)
            events.append(Event(exit_day, exit_order, exit_price, exit_reason, *trigger))
        if status == "보유 중":
            position = "롱 보유" if side == "buy" else "공매도 보유"
            open_entry = entry_event
    return SideResult(last, tuple(events), position, open_entry, last_exit=last_exit)

def high_low_conditions(item, conditions, weekly):
    unit = "주봉" if weekly else "거래일봉"
    action = conditions["action"]
    regime = conditions["target_regime"]
    price_enabled, interval_enabled = conditions["swing"]
    pending, opposite = [], []
    if conditions["regime"] == regime and (item.open_entry is not None or conditions["can_enter"]):
        if price_enabled or interval_enabled:
            level, target = conditions["order"] or (None, None)
            if level is not None:
                buying = action in ("매수", "환매수")
                direction = "이하" if buying else "이상"
                close = conditions["close"]
                gap = close - level if buying else level - close
                move = "하락" if buying else "상승"
                distance = (f"{price_text(gap)} {move} 필요" if gap > 0
                            else "종가 기준 가격 조건 충족 · 다음 봉 체결 확인")
                pending.append(f"지정가 {price_text(level)} {direction} 대기 "
                               f"(종가 {price_text(close)} · {distance})")
            if interval_enabled and target is not None and target > conditions["index"]:
                remaining = target - conditions["index"]
                pending.append(f"저점간격 종가 체결까지 {remaining}{unit} 남음")
            if not pending and conditions["order"] is None:
                pending.append("가격차·저점간격 산정에 필요한 확정 고점·저점 대기")
        else:
            remaining = max(0, conditions["delay"] - conditions["next_age"])
            when = f"{remaining}{unit} 추가 경과 후 시가" if remaining else "다음 봉 시가"
            pending.append(f"{when} 대기")
    if pending:
        pending = [f"{regime} 국면 충족 · {action} 대기 · " + " / ".join(pending)]

    if item.open_entry is not None:
        if price_enabled or interval_enabled:
            modes = [mode for enabled, mode in ((price_enabled, "가격차 지정가"), (interval_enabled, "저점간격 종가"))
                     if enabled]
            opposite.append(f"{regime} 국면에서 {' 또는 '.join(modes)} {action}")
            level, target = conditions["order"] or (None, None)
            if level is not None:
                opposite.append(f"지정가 {price_text(level)}")
        else:
            opposite.append(f"{regime} 국면 {conditions['delay']}{unit} 지연 후 시가 {action}")
        if conditions["stop"] is not None:
            opposite.append(f"ATR 손절가 {price_text(conditions['stop'])}")
        if conditions["rally_target"] is not None:
            move = "급락" if action == "환매수" else "급등"
            target = price_text(conditions["rally_target"])
            opposite.append(f"{move} 합계 {target}% 이상")
            observed = conditions["rally_value"]
            if pd.notna(observed) and observed < conditions["rally_target"]:
                remaining = conditions["rally_target"] - observed
                pending.append(f"{move} {action} 대기 · 현재 합계 {price_text(observed)}% / "
                               f"기준 {target}% · {price_text(remaining)}%p 남음")
    return replace(item, pending=" / ".join(pending), opposite="\n".join(opposite))

def rsi_opposite(item, settings, side, latest_rsi):
    if item.open_entry is None:
        return item

    def level(name):
        return price_text(settings[name])

    if side == "buy":
        rules = (
            f"과매수 RSI ≥ {level('OVERBOUGHT_SELL')} "
            f"(RSI ≥ {level('OVERBOUGHT_HOLD_LEVEL')} 연속 {settings['OVERBOUGHT_HOLD_WEEKS']}봉이면 유예)",
            f"상승 추세 이탈 RSI ≤ {level('TREND_SELL')} "
            f"(RSI ≥ {level('TREND_LEVEL')} 연속 {settings['TREND_MIN_WEEKS']}봉 충족 후)",
            f"과매수 후 재진입 포지션 RSI ≤ {level('OVERBOUGHT_REBUY_EXIT')}",
            f"과매도 진입 후 장기 약세 회복 RSI ≥ {level('WEAK_RECOVERY')} "
            f"(기준 미만 상태가 직전 {settings['WEAK_MIN_WEEKS']}봉 이상 지속된 경우)",
        )
    else:
        rebound = {
            "과매수 매도": (
                f"조정 RSI ≤ {level('OVERBOUGHT_REBUY')} 또는 RSI가 처음 {level('STRONG_PULLBACK')} 이하가 된 뒤 "
                f"{settings['STRONG_WAIT_WEEKS']}번째 봉에서 RSI ≥ {level('STRONG_REBUY')}"
            ),
            "과매수 후 재매수 청산": f"회복 RSI ≥ {level('OVERBOUGHT_EXIT_RECOVERY_BUY')}",
            "장기 약세 후 회복 매도": f"약세 재매수 RSI < {level('WEAK_REBUY_BELOW')}",
            "상승 유지 후 이탈 매도": (
                f"조정 RSI ≤ {level('TREND_REBUY_AT_OR_BELOW')} 또는 회복 RSI ≥ {level('TREND_LEVEL')}"
            ),
        }.get(item.open_entry.reason)
        rules = tuple(rule for rule in (
            rebound, f"과매도 RSI ≤ {level('OVERSOLD_BUY')}",
            f"자본 소진 종가 ≥ {price_text(2 * item.open_entry.price)}",
        ) if rule)
    return replace(item, opposite="\n".join((f"최근 RSI {price_text(latest_rsi)}", *rules)))

def ma_entries(prices, config, signal_start):
    day = prices.index[-1] if len(prices) else None
    status = None
    if not config:
        status = "설정 없음"
    elif len(prices) <= config["periods"][0] or not prices[["open", "close"]].gt(0).all().all():
        status = "평가 자료 부족"
    elif signal_start is not None and day < signal_start:
        status = "판정 시작일 이전"
    if status:
        return {("ma_daily", side): SideResult(None, (), status) for side in SIDES}
    pos, pending = ma_optimize.daily(prices, config)
    periods = ma_optimize.display(config["periods"])
    result = {}
    for side, direction in zip(SIDES, (1, -1)):
        name = SIDE_NAMES[side]
        holding = pos[-1] == direction
        entry_order, exit_order = ("Buy", "Sell") if direction == 1 else ("Sell", "Buy")
        entry = None
        events = ()
        if holding:
            i = int((pos != direction).nonzero()[0][-1]) + 1
            entry = Event(prices.index[i], entry_order, prices.open.iat[i],
                          f"MA {periods} · {name} 진입", ("전일 종가", prices.close.iat[i-1]),
                          ("시가", prices.open.iat[i]))
            if entry.day == day:
                events = (entry,)
        elif pos[-2] == direction:
            events = (Event(day, exit_order, prices.open.iat[-1], f"MA {periods} · {name} 청산",
                            ("전일 종가", prices.close.iat[-2]), ("시가", prices.open.iat[-1])),)
        notice = ""
        if holding != (pending == direction):
            notice = f"다음 시가 {name} " + ("청산" if holding else "진입")
        last_exit = None
        exits = ((pos[:-1] == direction) & (pos[1:] != direction)).nonzero()[0]
        if len(exits):
            j = int(exits[-1]) + 1
            last_exit = Event(prices.index[j], exit_order, prices.open.iat[j], f"MA {periods} · {name} 청산")
        result["ma_daily", side] = SideResult(day, events, f"{name} 보유" if holding else "현금",
                                              entry, notice, last_exit=last_exit)
    return result

def calculate(data, end, settings, *, start=None, signal_start=None, ma_settings=None):
    if ma_settings is None:
        raise ValueError("Missing MA settings")
    result = {}
    for asset, prices in data.items():
        entries = ma_entries(prices, ma_settings.get(asset), signal_start)
        day = prices.index[-1] if not prices.empty else None
        close = prices.close.iloc[-1] if not prices.empty else None
        result[asset] = (day, close, entries)
        weekly_prices = high_low_weekly2.weekly_prices(prices, end)
        for key, _, weekly, use_rsi, _ in STRATEGIES:
            strategy_start = pd.Timestamp(rsi.rsi.START_DATE if use_rsi else high_low.START_DATE)
            if start is not None:
                strategy_start = max(start, strategy_start)
            valid = rsi.usable(prices) if use_rsi else (
                not prices.empty and prices[list(high_low_weekly2.OHLC)].gt(0).all().all()
                and prices[list(high_low_weekly2.OHLC)].abs().lt(float("inf")).all().all())
            for side in SIDES:
                applied = settings[key, side].get(asset)
                if applied is None:
                    entries[key, side] = SideResult(None, (), "설정 없음")
                    continue
                entries[key, side] = SideResult(None, (), "평가 자료 부족")
                if not valid:
                    continue
                if use_rsi:
                    frame = rsi.market_frame(prices, end, applied["RSI_WEEKS"], daily=not weekly)
                    day = frame.loc[strategy_start:, "rsi"].last_valid_index()
                    if day is not None and signal_start is not None and day < signal_start:
                        entries[key, side] = SideResult(day, (), "판정 시작일 이전")
                        continue
                    _, _, trades, history = rsi.run_strategy(frame, strategy_start, applied, side, daily=not weekly)
                    if history:
                        day = history[-1][0]
                        item = latest_events(trades, day, day, side, rsi_signal_points(history, applied))
                        entries[key, side] = rsi_opposite(item, applied, side, history[-1][2])
                else:
                    weeks_or_days = applied["RANGE_SESSIONS"]
                    frame = (high_low_weekly2.with_range(weekly_prices, end, weeks_or_days) if weekly
                             else high_low.daily_bars(prices, end, weeks_or_days))
                    if (not frame.empty and frame.open_date.iloc[-1] >= strategy_start
                            and signal_start is not None and frame.index[-1] < signal_start):
                        entries[key, side] = SideResult(frame.index[-1], (), "판정 시작일 이전")
                        continue
                    history, account = high_low.simulate(frame, strategy_start, settings=applied,
                                                         daily_details=False, short=side == "sell", track_signals=True)
                    if history:
                        first, last = history[-1][:2]
                        item = latest_events(account.trades, first, last, side, account.signal_points)
                        entries[key, side] = high_low_conditions(item, account.latest_conditions, weekly)
    return result

def price_text(price):
    if price is None or pd.isna(price):
        return "—"
    precision = 2 if price <= 100 else 1
    return f"{price:,.{precision}f}"

def signal_value(point):
    if point is None:
        return "—"
    label, value = point
    if isinstance(value, pd.Timestamp):
        return f"{label} {value.date()}"
    if label.endswith("(봉)"):
        return f"{label} {value:d}"
    return f"{label} {price_text(value)}"
