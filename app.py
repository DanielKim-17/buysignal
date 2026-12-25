from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from html import escape
from pathlib import Path
import json
import altair as alt
import pandas as pd
import streamlit as st
from engine import view as sv, trade as tn

CONFIG = Path(__file__).resolve().with_name("strategies.json")


def master_files():
    return [CONFIG, *sorted(CONFIG.parent.joinpath("engine").glob("*.py"))]


@st.cache_data(show_spinner=False)
def settings(versions):
    params = json.loads(CONFIG.read_text(encoding="utf-8"))
    ma = params.pop("ma_daily")
    return {(key,"buy"):values for key,values in params.items()}, ma


KEYS = tn.DISPLAY_STRATEGIES

LABEL = tn.HIGHLIGHT_LABELS

ASSETS = [k for k in tn.ASSET_ORDER if k in sv.SYMBOLS and k not in ('ZB','USD_KRW','JPY_KRW')]

@st.cache_data(ttl=25, max_entries=3, show_spinner=False)
def quotes(start, end, refresh=None):
    with ThreadPoolExecutor(max_workers=5) as pool:
        rows = list(pool.map(partial(sv.fetch, ohlc=True), [(k,start,end) for k in ASSETS]))
    return ({k:b for k,b,e in rows if not e}, {k:e for k,b,e in rows if e}, datetime.now(sv.KST))

def selected(asset):
    return [key for key in KEYS if LABEL[key] in tn.HIGHLIGHT_STRATEGIES[asset][0]]

def majority(votes):
    yes, no = votes.count(True), votes.count(False)
    total = len(votes)
    if yes*2 > total:
        result = '매수·보유'
    elif no*2 > total:
        result = '청산·대기'
    else:
        result = '동률' if yes+no == total else '판정 보류'
    return result, f'{yes} / {no} / {total-yes-no}'

def direction(item):
    if item is None or item.position not in ('현금','롱 보유'):
        return '미확인', None
    if item.pending.startswith('다음 시가 롱'):
        enter = item.open_entry is None
        return ('매수 예정' if enter else '청산 예정'), enter
    if item.open_entry is not None:
        return ('매수' if item.open_entry in item.events else '보유'), True
    return ('청산' if any(e.order=='Sell' for e in item.events) else '대기'), False

@st.cache_data(max_entries=52, show_spinner=False)
def trade_results(asset, bars, end, versions):
    cfg, ma = settings(versions)
    result = tn.calculate({asset:bars}, end, cfg, start=pd.Timestamp(tn.DATA_START_DATE),
                          signal_start=pd.Timestamp(tn.SIGNAL_START_DATE), ma_settings=ma)
    return {key:result[asset][2][key,'buy'] for key in KEYS}

def summarize(data, end, versions, month, scores, errors):
    rows, details = [], {}
    for asset in ASSETS:
        bars = data.get(asset)
        base, items = None, {}
        if bars is not None:
            try:
                base = sv.inspect_signal(asset,data,month,scores.get(asset))
            except Exception as exc:
                errors.append(f'{asset} · SignalView · {exc}')
            try:
                items = trade_results(asset,bars,end,versions)
            except Exception as exc:
                errors.append(f'{asset} · TradeNow · {exc}')
        details[asset] = base, items
        status = base[0] if base else '미확인'
        vote = {'매수':True,'보유':True,'목표 보유':True,'매도':False,'대기':False,'목표 현금':False}.get(status)
        votes = [vote]
        signals = {'SignalView':'★ '+status.replace('매도','청산')}
        for key in KEYS:
            label, target = direction(items.get(key))
            chosen = key in selected(asset)
            if chosen:
                votes.append(target)
            signals[LABEL[key]] = ('★ ' if chosen else '')+label
        final, count = majority(votes)
        rows.append({'상품':asset,'최종 신호':final,'보유/현금/?':count,
                     '종가':sv.num(bars.close.iat[-1]) if bars is not None else '—',
                     '일봉':str(bars.index[-1].date()) if bars is not None else '—',**signals})
    return pd.DataFrame(rows), details

def rules(key,c):
    if not c:
        return '설정 없음','설정 없음'
    if key=='ma_daily':
        slow,fast=c['periods']
        return (f'종가가 {slow}일선을 상향 돌파하거나, {slow}일선 위에서 {fast}일선을 상향 돌파하면 다음 시가 매수',
                f'종가가 {slow}일선을 하향 돌파하면 다음 시가 청산')
    if key.startswith('rsi'):
        buy = (f"RSI({c['RSI_WEEKS']}) ≤ {c['OVERSOLD_BUY']} 과매도 진입. "
               f"과매수 청산 후 ≤ {c['OVERBOUGHT_REBUY']} 또는 ≤ {c['STRONG_PULLBACK']} 도달 후 "
               f"{c['STRONG_WAIT_WEEKS']}번째 봉에서 ≥ {c['STRONG_REBUY']}이면 재진입. "
               f"추세 이탈 청산 후 ≤ {c['TREND_REBUY_AT_OR_BELOW']} 또는 ≥ {c['TREND_LEVEL']}. "
               f"약세 회복 청산 후 < {c['WEAK_REBUY_BELOW']}. 과매수 재진입분 청산 후 ≥ {c['OVERBOUGHT_EXIT_RECOVERY_BUY']}.")
        if c['BUY_FIRST_RSI_WEEK']:
            buy += ' 첫 유효 RSI 봉에서 매수.'
        sell = (f"RSI ≥ {c['OVERBOUGHT_SELL']} (단, ≥ {c['OVERBOUGHT_HOLD_LEVEL']} 연속 {c['OVERBOUGHT_HOLD_WEEKS']}봉이면 유예). "
                f"RSI ≥ {c['TREND_LEVEL']} 연속 {c['TREND_MIN_WEEKS']}봉 충족 후 ≤ {c['TREND_SELL']}. "
                f"과매수 후 재진입분은 ≤ {c['OVERBOUGHT_REBUY_EXIT']}. 과매도 진입 후 "
                f"{c['WEAK_RECOVERY']} 미만 {c['WEAK_MIN_WEEKS']}봉 이상 지속 후 해당 기준 회복 시 청산.")
        return buy,sell
    def order(side):
        modes=[]
        if c[side+'_PRICE_SWING']=='Y':
            modes.append(f"고저 가격차 × {c['PRICE_SWING_MULTIPLIER']} 지정가")
        if c[side+'_INTERVAL']=='Y':
            modes.append('저점 간격에 따른 종가 주문')
        return ' 또는 '.join(modes) or f"{c[side+'_DELAY']}봉 지연 후 시가"
    return (f"최근 {c['LOW_LOOKBACK_SESSIONS']}봉의 확정 저점으로 상승 국면 판정 후 "+order('BUY'),
            f"최근 {c['HIGH_LOOKBACK_SESSIONS']}봉의 확정 고점으로 하락 국면 판정 후 "+order('SELL')+
            f". {c['RALLY_SESSIONS']}봉 양봉 상승률 합계 {c['RALLY_PCT']}% 급등 청산, "
            f"손절 거리 ATR({c['N_PERIODS']}) × {c['STOP_MULTIPLIER']}")

def show_conditions(asset,cfg,ma):
    st.markdown('**SignalView · '+sv.GUIDE[asset][1]+'**')
    st.write('매수　'+sv.RULES[asset][0])
    st.write('청산　'+sv.RULES[asset][1])
    st.caption('예시　'+sv.GUIDE[asset][3])
    st.caption('RSI는 이전 청산 사유에 따라 재진입 조건이 달라집니다. HL은 확정 고점·저점과 횡보 범위로 국면을 구분합니다. 봉 수는 해당 전략의 일봉 또는 주봉 기준입니다.')
    for key in KEYS:
        c = ma.get(asset) if key=='ma_daily' else cfg[key,'buy'].get(asset)
        buy,sell = rules(key,c)
        st.markdown('**'+('★ ' if key in selected(asset) else '')+LABEL[key]+'**')
        st.write('매수　'+buy)
        st.write('청산　'+sell)
        if key.startswith('high') and c:
            st.caption(f"고저점 좌우 {c['PIVOT_LEFT_SESSIONS']}·{c['PIVOT_RIGHT_SESSIONS']}봉 / 이전 {c['COMPARE_SWINGS']}개 비교 ({c['COMPARE_SWINGS_MODE']}) / 횡보 {c['RANGE_SESSIONS']}봉 · 폭 조정 {c['RANGE_HALF_WIDTH']}% / 돌파 후 {c['BREAKOUT_WAIT_SESSIONS']}봉 대기")

def detail(asset,data,end,base,items,cfg,ma):
    bars=data[asset]
    st.markdown(f"**{sv.GUIDE[asset][0]} · {sv.SYMBOLS[asset]}**　{bars.index[-1]:%Y-%m-%d} 일봉")
    for col,name,key in zip(st.columns(4),['시가','고가','저가','종가'],['open','high','low','close']):
        col.metric(name,sv.num(bars[key].iat[-1]))
    if bars.isna().any().any():
        st.warning('일봉 가격 누락으로 일부 전략을 평가할 수 없습니다. 누락값은 대체하지 않습니다.')
    prices=bars[['close']].rename_axis('day').reset_index()
    low,high=prices.close.min(),prices.close.max()
    padding=(high-low)*0.03 or abs(high)*0.01
    st.caption(f'조회 기간 {bars.index[0]:%Y-%m-%d} ~ {bars.index[-1]:%Y-%m-%d} · 최저 종가 {sv.num(low)} · 최고 종가 {sv.num(high)}')
    chart=alt.Chart(prices).mark_line().encode(
        x=alt.X('day:T',title=None,axis=alt.Axis(format='%Y-%m')),
        y=alt.Y('close:Q',title='종가',axis=alt.Axis(format=',.2f'),
                scale=alt.Scale(domain=[float(low-padding),float(high+padding)],zero=False,nice=False)),
        tooltip=[alt.Tooltip('day:T',title='거래일',format='%Y-%m-%d'),
                 alt.Tooltip('close:Q',title='종가',format=',.2f')]
    ).properties(height=380)
    st.altair_chart(chart,width='stretch')
    if base:
        status,day,price,line,tests,notes,events,parts=base
        st.markdown('#### ★ SignalView · '+status.replace('매도','청산'))
        records=sv.recent_reasons(asset,data,sv.num) if events else []
        st.html(sv.explain(asset,tests,parts,status,sv.num(bars.close.iat[-1]),line,records))
        for note in notes:
            st.caption(note)
        if events:
            with st.expander('SignalView 최근 전환 이력'):
                st.dataframe(events,hide_index=True,width='stretch')
    for key,item in items.items():
        status,_=direction(item)
        title=('★ ' if key in selected(asset) else '')+LABEL[key]+' · '+status
        with st.expander(title+('　'+str(item.day.date()) if item.day is not None else '')):
            if status=='미확인':
                st.warning(item.position)
                continue
            c=ma[asset] if key=='ma_daily' else cfg[key,'buy'][asset]
            buy,sell=rules(key,c)
            if key.startswith('rsi'):
                daily=key.endswith('daily')
                r=tn.rsi.market_frame(bars,end,c['RSI_WEEKS'],daily=daily)
                start=max(pd.Timestamp(tn.DATA_START_DATE),pd.Timestamp(tn.rsi.rsi.START_DATE))
                _,_,trades,history=tn.rsi.run_strategy(r,start,c,'buy',daily=daily)
                _,_,value,trend,weak,strong,*_=history[-1]
                st.write(f"현재 RSI({c['RSI_WEEKS']})　{sv.num(value)}")
                st.caption(f"연속 봉 수　추세 {trend}/{c['TREND_MIN_WEEKS']} · 약세 {weak}/{c['WEAK_MIN_WEEKS']} · 강세 {strong}/{c['OVERBOUGHT_HOLD_WEEKS']}")
                if not item.open_entry:
                    buy=f"과매도 RSI ≤ {c['OVERSOLD_BUY']}"
                    if trades:
                        _,_,day,_,_,price,_,_,reason,_=trades[-1]
                        st.write(f"최근 청산　{day:%Y-%m-%d} · {sv.num(price)} · {reason}")
                        extra={
                            '과매수 매도':f"RSI ≤ {c['OVERBOUGHT_REBUY']} 또는 RSI가 처음 {c['STRONG_PULLBACK']} 이하가 된 뒤 {c['STRONG_WAIT_WEEKS']}번째 봉에서 ≥ {c['STRONG_REBUY']}",
                            '과매수 후 재매수 청산':f"RSI ≥ {c['OVERBOUGHT_EXIT_RECOVERY_BUY']}",
                            '상승 유지 후 이탈 매도':f"RSI ≤ {c['TREND_REBUY_AT_OR_BELOW']} 또는 ≥ {c['TREND_LEVEL']}",
                            '장기 약세 후 회복 매도':f"RSI < {c['WEAK_REBUY_BELOW']}",
                        }.get(reason)
                        if extra:
                            buy=extra+' 또는 '+buy
            elif key=='ma_daily':
                for period in c['periods']:
                    avg=bars.close.rolling(period).mean().iat[-1]
                    st.write(f'{period}일선　{sv.num(avg)}　·　종가 대비 위치 {bars.close.iat[-1]/avg-1:+.2%}')
            else:
                weekly=key.endswith('weekly')
                n=c['RANGE_SESSIONS']
                frame=(tn.high_low_weekly2.with_range(tn.high_low_weekly2.weekly_prices(bars,end),end,n)
                       if weekly else tn.high_low.daily_bars(bars,end,n))
                _,account=tn.high_low.simulate(frame,max(pd.Timestamp(tn.DATA_START_DATE),pd.Timestamp(tn.high_low.START_DATE)),
                                               settings=c,daily_details=False,short=False,track_signals=True)
                state=account.latest_conditions
                st.write(f"현재 {state['regime']} 국면　·　{state['action']}에 필요한 국면은 {state['target_regime']}입니다.")
            events=list(item.events)
            if item.open_entry and item.open_entry not in events:
                events.insert(0,item.open_entry)
            for event in events:
                st.write(f"{event.day:%Y-%m-%d}　{'매수' if event.order=='Buy' else '청산'} {sv.num(event.price)} · {event.reason}")
                if event.reference or event.observed:
                    st.caption(' / '.join(tn.signal_value(p) for p in (event.reference,event.observed) if p))
            if item.pending:
                st.info(item.pending)
            st.markdown('**다음 청산 조건**' if item.open_entry else '**다음 매수 조건**')
            st.text((item.opposite or sell) if item.open_entry else buy)

def color(value):
    if value=='매수·보유':
        return 'background-color:#066653;color:white;font-weight:bold'
    if value=='청산·대기':
        return 'background-color:#98423e;color:white;font-weight:bold'
    if value in ('동률','판정 보류'):
        return 'background-color:#ffe4c2;color:#733506'
    if value.startswith('★'):
        return 'background-color:#fff4cb;color:#503806;font-weight:bold'
    return ''

def daily_caption(frame):
    dates=frame['일봉']
    valid=dates[dates!='—']
    if valid.empty:
        return '일봉 기준일 미확인'
    common=valid.value_counts().idxmax()
    parts=[f'일봉 기준일 {common}']
    for day,group in frame[dates!=common].groupby('일봉'):
        label=day if day!='—' else '미확인'
        parts.append(f"{', '.join(group['상품'])} {label}")
    return '　·　'.join(parts)

def summary_table(frame,details,data):
    table=['''<style>
    .trade-summary{max-width:100%;overflow:auto;max-height:510px}
    .trade-summary table{border-collapse:separate;border-spacing:0;width:100%;font-variant-numeric:tabular-nums}
    .trade-summary table :is(td,th){font-size:14px;white-space:nowrap;padding:0 4px;height:32px;text-align:center;border:0;border-bottom:1px solid #8899aa44}
    .trade-summary th{position:sticky;top:0;background:#24394d;color:white;z-index:2}
    .trade-summary tr>:first-child{position:sticky;left:0;background:#24394d;color:white;text-align:left;z-index:1}
    .trade-summary thead th:first-child{z-index:3}
    .trade-summary small{margin-left:3px;font-size:12px;font-weight:400;opacity:.86}
    </style><div class="trade-summary"><table><thead><tr>''']
    columns=frame.columns.drop('일봉')
    table.extend(f'<th>{escape(c)}</th>' for c in columns)
    table.append('</tr></thead><tbody>')
    for row in frame.to_dict('records'):
        base,items=details[row['상품']]
        bars=data.get(row['상품'])
        watch=row['최종 신호']=='매수·보유' and bars is not None
        below=[]
        refs={}
        if base and base[2]!='—':
            refs['SignalView']=(base[1],base[2],'신호 종가')
            if watch and base[0] in ('매수','보유') and bars.close.iat[-1]<bars.close.at[pd.Timestamp(base[1])]:
                below.append(f'SignalView {base[2]} ({base[1]})')
        for key,item in items.items():
            if direction(item)[1] is None:
                continue
            if item.pending.startswith('다음 시가 롱'):
                refs[LABEL[key]]=(row['일봉'],row['종가'],'예정 신호 종가 · 체결 전')
            else:
                event=item.open_entry or getattr(item,'last_exit',None)
                if event is None:
                    event=next((e for e in reversed(item.events) if e.order=='Sell'),None)
                if event:
                    if watch and item.open_entry and key in selected(row['상품']) and bars.close.iat[-1]<event.price:
                        below.append(f'{LABEL[key]} {sv.num(event.price)} ({event.day:%Y-%m-%d})')
                    refs[LABEL[key]]=(str(event.day.date()),sv.num(event.price),
                                      '진입가' if item.open_entry else '청산가')
        table.append('<tr>')
        for col in columns:
            value=row[col]
            title=price=''
            if col in refs:
                day,amount,kind=refs[col]
                title=escape(f'{day} · {kind} {amount}')
                price=f'<small>{escape(amount)}</small>'
            style=color(value)
            if col=='최종 신호' and below:
                style='background-color:#ffad32;color:#412400;font-weight:bold'
                title=escape('현재가가 다음 보유 기준가보다 낮습니다 · '+' / '.join(below))
                value='◆ '+value
            table.append(f'<td style="{style}" title="{title}">{escape(value)}{price}</td>')
        table.append('</tr>')
    table.append('</tbody></table></div>')
    return ''.join(table)

def main():
    st.set_page_config(page_title='통합 매매 신호',layout='wide',initial_sidebar_state='collapsed')
    st.title('통합 매매 신호')
    with st.sidebar:
        st.header('조회 설정')
        interval=st.selectbox('자동 갱신',['수동','30초','1분','5분'])
        closed=st.checkbox('각 상품의 마지막 일봉 제외')
        if st.button('Yahoo 다시 조회'):
            st.session_state.refresh = datetime.now(sv.KST)
        st.subheader('곡물 계절성')
        today=datetime.now(sv.KST).date()
        with st.form('grain_settings'):
            chosen=st.date_input('체결 예정 월 선택',today,key='grain_date')
            st.caption('과거 10년 해당 월의 평균 수익률을 입력하세요. 빈칸은 미확인입니다.')
            inputs={k:st.number_input(f'{sv.GUIDE[k][0]} (%)',value=None,format='%.4f',key='grain_'+k) for k in sv.GRAINS}
            if st.form_submit_button('조회',type='primary'):
                st.session_state.applied_grains=(chosen.strftime('%Y-%m'),inputs)
                st.session_state.refresh = datetime.now(sv.KST)
        month,scores=st.session_state.get('applied_grains',(today.strftime('%Y-%m'),{}))
        st.caption('적용 중 · '+month+' · '+' / '.join(sv.GUIDE[k][0]+' '+(f'{scores[k]:+.4f}%' if scores.get(k) is not None else '미입력') for k in sv.GRAINS))
    every={'수동':None,'30초':30,'1분':60,'5분':300}[interval]

    @st.fragment(run_every=every)
    def live():
        today=datetime.now(sv.KST).date()
        start=(pd.Timestamp(today)-pd.DateOffset(years=2)).date()
        st.subheader('01　Summary')
        with st.spinner('Yahoo Finance 일봉 조회 및 전략 계산 중…'):
            data,bad,stamp=quotes(start,today,st.session_state.get("refresh"))
            errors=[f'{k} · {v}' for k,v in bad.items()]
            if closed:
                data={k:b.iloc[:-1] for k,b in data.items()}
            end=pd.Timestamp(today)
            versions=tuple(p.stat().st_mtime_ns for p in master_files())
            cfg,ma=settings(versions)
            frame,details=summarize(data,end,versions,month,scores,errors)
        st.caption(f'Yahoo Finance · {stamp:%Y-%m-%d %H:%M:%S} KST 조회 · 최근 2년 · 최신 일봉 {"제외" if closed else "포함 (장중 변동 가능)"} · 주봉은 별도 평가일 적용')
        for col,name in zip(st.columns(4),['매수·보유','청산·대기','동률','판정 보류']):
            col.metric(name,int(frame['최종 신호'].eq(name).sum()))
        st.caption(daily_caption(frame))
        st.html(summary_table(frame,details,data))
        st.caption('🟧 ◆ 매수·보유 중 현재가가 ★ 전략 한 개 이상의 보유 기준가보다 낮습니다. 마우스를 올리면 해당 기준가와 날짜를 볼 수 있습니다. 추가 매수 신호는 아닙니다.')
        st.caption('작은 숫자는 SignalView의 전환 종가, TradeNow의 진입가 또는 최근 청산가입니다. MA 예정은 신호 종가입니다. 칸에 마우스를 올리면 날짜가 보입니다. 이력이 없으면 가격은 생략합니다.')
        st.caption('★ SignalView와 상품별 TradeNow 강조 전략만 각 1표입니다. 보유 / 현금 / 미확인 순서로 집계합니다. 최종 신호는 목표 상태이며 신규 주문을 뜻하지 않습니다.')
        st.caption('매수·보유는 보유표, 청산·대기는 현금표입니다. MA의 다음 시가 예정 신호는 예정 방향으로 반영합니다. 전체 지정 표의 과반이 필요하며 미확인으로 과반을 결정할 수 없으면 보류합니다.')
        st.caption('처음에는 미보유로 계산합니다. 조회 시작일과 시세가 달라 장기 DB 기반 TradeNow와 결과가 다를 수 있습니다.')
        for err in errors:
            st.warning(err)
        stale=[k for k,b in data.items() if (end-b.index[-1]).days>=4]
        if stale:
            st.warning('최근 일봉이 4일 이상 지난 상품　'+', '.join(stale))
        asset=st.selectbox('매매조건과 상세조건을 볼 상품',ASSETS,format_func=lambda k:sv.GUIDE[k][0]+' · '+k)
        st.subheader('02　매매조건')
        with st.expander('전략별 매수와 청산 규칙 · '+asset):
            show_conditions(asset,cfg,ma)
        st.subheader('03　상세조건')
        if asset in data:
            detail(asset,data,end,*details[asset],cfg,ma)
        else:
            st.warning('일봉 조회 실패로 상세 판정을 할 수 없습니다.')
    live()

if __name__ == "__main__":
    main()
