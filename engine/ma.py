import numpy as np

def target(pos, up220, down220, bull, bear, up20, down20, early):
    if bull and (up220 or up20):
        return 1
    if bear and down20:
        return -1
    if pos == 1 and (down220 or (early and down20)):
        return 0
    if pos == -1 and (up20 or up220):
        return 0
    return pos
def signal(close, period):
    d = close - close.rolling(period).mean()
    return tuple(x.to_numpy() for x in (
        d > 0, d < 0, (d > 0) & (d.shift() <= 0), (d < 0) & (d.shift() >= 0)))

def positions(slow, fast):
    bull, bear, up, down = slow
    _, _, rise, fall = fast
    buy = up | (bull & rise)
    sell = bear & fall
    # The last entry or exit signal determines each side independently.
    i = np.arange(1, len(up)+1)
    latest = lambda mask: np.maximum.accumulate(i * mask)
    long = latest(buy) > latest(down)
    short = latest(sell) > latest(up | rise)
    assert not (long & short).any()
    return np.r_[0, long[:-1].astype(int) - short[:-1].astype(int)]
def daily(prices, config):
    slow, fast = config["periods"]
    x, y = signal(prices.close, slow), signal(prices.close, fast)
    pos = positions(x, y)
    pending = target(int(pos[-1]), x[2][-1], x[3][-1], x[0][-1], x[1][-1],
                     y[2][-1], y[3][-1], False)
    return pos, pending

def display(periods):
    return " / ".join(map(str, periods)) if periods else "—"
