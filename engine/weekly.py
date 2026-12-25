from . import high_low as daily

OHLC = ("open", "high", "low", "close")

def weekly_prices(prices, end):
    prices = prices.loc[:end].sort_index()
    weekly = daily.base.weekly_bars(prices, end)
    sessions = prices.index.to_series()
    first_session = sessions.groupby(prices.index.to_period("W-FRI")).transform("first")
    return weekly.assign(open_date=first_session)

def with_range(weekly, end, range_weeks=5):
    return weekly.loc[:end].assign(
        range_low=lambda bars: bars.low.rolling(range_weeks).min(),
        range_high=lambda bars: bars.high.rolling(range_weeks).max(),
    )
