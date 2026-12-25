from datetime import timedelta
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import yfinance as yf
from .signals import GUIDE, RULES, state, evaluate, explain, recent_reasons

def num(value):
    return f'{value:,.2f}' if np.isfinite(value) else '—'

SYMBOLS = dict(zip(GUIDE, [
    '^NDX','^GSPC','^RUT','GC=F','HG=F','BZ=F','ZC=F','ZS=F',
    'PL=F','ZW=F','^HSI','^STOXX50E','PA=F'
], strict=True))

KST = ZoneInfo('Asia/Seoul')

GRAINS = ('CORN','SOYBEAN')

def fetch(item, *, ohlc=False):
    key, start, end = item
    try:
        raw = yf.Ticker(SYMBOLS[key]).history(
            start=start.isoformat(), end=(end+timedelta(days=1)).isoformat(),
            interval='1d', auto_adjust=False, actions=False, timeout=10)
        if raw.empty:
            raise ValueError('Yahoo 응답에 일봉이 없습니다.')
        columns = ['Open','High','Low','Close'] if ohlc else ['Open','Close']
        frame = raw[columns].copy()
        frame.columns = frame.columns.str.lower()
        # Preserve exchange session dates, including Asia and US futures.
        frame.index = pd.to_datetime(frame.index).tz_localize(None).normalize()
        frame = frame.sort_index().loc[str(start):str(end)]
        if len(frame)<252 or not frame.index.is_unique:
            raise ValueError('일봉 부족 또는 중복')
        frame.loc[~np.isfinite(frame.open) | (frame.open<=0),'open']=np.nan
        if ohlc:
            for col in ('high','low'):
                frame.loc[~np.isfinite(frame[col]) | (frame[col]<=0),col]=np.nan
        if not np.isfinite(frame.close).all() or (frame.close<=0).any():
            raise ValueError('결측 또는 가격 오류')
        return key, frame, None
    except Exception as exc:
        return key, None, str(exc)[:180]

def grain_info(key, frame, month, score):
    p=frame.close
    tests=[]
    notes=[f'{month} 적용 · 월 첫 시가에 계절성이 바뀝니다. 이전 달의 보유 여부와 비교하세요.']
    target=None if score is None else score>0
    parts={}
    if score is not None:
        tests.append(('계절성 양수',score>0,f'직접 입력 {score:+.2f}%'))
    else:
        tests.append(('계절성 양수',None,'해당 월 10년 평균 입력 필요'))
        notes.append('10년 계절성 자료가 없습니다. 2년치 가격으로 월별 평균을 대체하지 않습니다.')
    line='월별 평균 0% 초과 시 보유'
    if key=='CORN':
        high=p.shift().rolling(70).max()
        low=p.shift().rolling(20).min()
        flag=state(p>high,p<low)
        tests.extend([('70일 고점 돌파',p.iat[-1]>high.iat[-1],'> '+num(high.iat[-1])),
                      ('20일 저점 이탈',p.iat[-1]<low.iat[-1],'< '+num(low.iat[-1]))])
        parts['가격 돌파']=flag
        on=flag.iat[-1]
        line=('돌파 유지 · 이탈 < '+num(p.tail(20).min()) if on else
              '돌파 대기 · 진입 > '+num(p.tail(70).max()))
        notes.append('가격과 계절성이 모두 켜져야 보유합니다. 계절성 해제 중에도 돌파 상태는 유지합니다.')
        if not on:
            target=False
    status='계절성 필요' if target is None else ('목표 보유' if target else '목표 현금')
    if score is None and key=='CORN' and target is False:
        notes.append('가격 돌파가 없어 계절성과 무관하게 목표는 현금입니다.')
    notes.append('과거 월별 입력이 없어 신규 주문과 전환 이력은 판정하지 않습니다.')
    return status, '—', '—', line, tests, notes, None, parts

def inspect_signal(key,data,month,score):
    b=data[key]
    if key in GRAINS:
        return grain_info(key,b,month,score)
    if key=='PLATINUM':
        if 'GOLD' not in data:
            raise ValueError('금 일봉 조회 실패로 상대가격 계산 불가')
        gold=data['GOLD'].close
        if gold.index[-1]<b.index[-1]:
            raise ValueError('금의 최신 거래일이 백금보다 이전입니다.')
    t,parts,tests,line,notes=evaluate(key,data,num=num)
    changes=np.flatnonzero(t.diff().fillna(0).to_numpy())
    if not len(changes):
        return '이력 부족','—','—','2년 내 전환 확인 불가',tests,notes,None,parts
    i=int(changes[-1])
    held=bool(t.iat[-1])
    status=('매수' if held else '매도') if i==len(t)-1 else ('보유' if held else '대기')
    events=[]
    for j in reversed(changes[-10:]):
        events.append({'신호일':str(t.index[j].date()),'방향':'매수' if t.iat[j] else '매도',
                       '신호 종가':num(b.close.iat[j]),
                       '다음 시가':num(b.open.iat[j+1]) if j+1<len(t) and pd.notna(b.open.iat[j+1]) else '미확인'})
    notes.append(f'마지막 전환 후 {len(t)-1-i}거래일 경과 · 다음 검토 방향은 {"매도" if held else "매수"}입니다.')
    if i+1<len(t) and pd.notna(b.open.iat[i+1]):
        notes.append(f'직전 전환 다음 시가 대비 기초자산 변동률 {b.close.iat[-1]/b.open.iat[i+1]-1:+.2%}')
    return status, str(t.index[i].date()), num(b.close.iat[i]), line,tests,notes,events,parts
