from pathlib import Path
import numpy as np
import pandas as pd
from streamlit.testing.v1 import AppTest
from unittest.mock import patch


def bars(symbol, **kwargs):
    days = pd.bdate_range(end=pd.Timestamp(kwargs['end']) - pd.Timedelta(days=1), periods=490)
    rng = np.random.default_rng(sum(map(ord, symbol.ticker)))
    close = 100 * np.exp(rng.normal(0, .015, len(days)).cumsum())
    return pd.DataFrame(dict(Open=close, High=close*1.01, Low=close*.99, Close=close), index=days)


if __name__ == '__main__':
    with patch('yfinance.Ticker.history', bars):
        app = AppTest.from_file(str(Path(__file__).with_name('app.py')), default_timeout=60).run()
        assert not app.exception and not app.warning, (app.exception, app.warning)
        summary = app.get('html')[0].proto.body
        assert summary.count('<tr>') == 14 and '<th>일봉</th>' not in summary
        select = app.main.selectbox[0]
        assert len(select.options) == 13
        for index in select.options:
            app.main.selectbox[0].select(index.split()[-1]).run()
            assert not app.exception and not app.error, index
        app.number_input[1].set_value(1.2)
        app.button[-1].click().run()
        assert app.session_state['applied_grains'][1]['SOYBEAN'] == 1.2
        assert not app.exception
        print('PASS - 13 assets and seasonal form')

