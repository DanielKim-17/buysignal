from html import escape
import numpy as np
import pandas as pd

GUIDE = {
 'NASDAQ100': ('나스닥 100','9일선 추세 + 80일 저점 반등','추세 또는 직전 80일 최저 종가 이탈 시 보유. 반등은 5일 최고 종가 돌파로 종료.','80일 저점 17,000에서 16,950으로 내리면 반등 매수. 5일 고점 17,300을 넘어도 추세 전략이 보유면 유지한다.'),
 'SP500': ('S&P 500','9일선 추세 + RSI(2)','추세 또는 RSI(2) < 25에서 보유. 반등은 RSI > 90에서 종료.','추세 전략이 비어 있을 때 RSI 22면 매수, 90이면 유지, 91이고 추세도 비었으면 매도한다.'),
 'RUSSELL2000': ('러셀 2000','9일선·3일 상승 + 40일선 확인','종가가 9일선과 3일 전 종가를 모두 초과하면 매수. 추세 매도 조건과 40일선 미만을 동시에 충족하면 매도.','9일선 2,000, 3일 전 2,020이면 2,030에 매수 신호. 추세 청산 조건이라도 40일선 위면 보유한다.'),
 'GOLD': ('금','9일선 추세 + RSI(10)','추세 또는 RSI(10) < 25에서 보유. 반등은 RSI > 60에서 종료.','추세 청산일에 RSI 23이면 보유 유지. 이후 61이 되고 추세도 비어야 매도한다.'),
 'COPPER': ('구리','10일선 + 하락률','10일선 초과 시 매수. 200일선 미만이고 10거래일 전보다 5% 이상 하락 시 매도.','10일 전 4.40, 200일선 4.25라면 4.18은 정확히 5% 하락이므로 매도한다.'),
 'BRENT': ('브렌트유','55·20 돌파','55일 최고 종가 돌파 시 매수, 20일 최저 종가 이탈 시 매도.','최고 82를 넘어 82.5면 매수. 이후 최저 76 아래 75.9면 매도한다.'),
 'CORN': ('옥수수','70·20 돌파 + 계절성','70일 최고 종가 돌파부터 20일 최저 종가 이탈까지 가격 신호 유지. 계절성도 양수인 동안만 보유.','돌파 중 4월 평균 −1%라면 대기. 5월 평균 +2%이고 가격 신호가 유지되면 첫 시가에 매수한다.'),
 'SOYBEAN': ('대두','10년 계절성','최근 10년 같은 달 수익률의 산술평균이 양수이면 보유, 0 이하이면 현금. 월 첫 거래일 시가 적용.','지난 10개 4월 수익률 합이 +18%면 평균 +1.8%로 4월 보유. 5월 평균이 0%면 첫 시가에 청산한다.'),
 'PLATINUM': ('백금','백금/금 상대가격','백금 ÷ 금의 160일 Z 점수가 −1.5 미만이면 백금 매수, 0 이상이면 매도. 표본표준편차 사용.','비율 0.496, 평균 0.55, 표준편차 0.03이면 Z가 −1.8이므로 매수한다. 금은 신호 계산에만 쓴다.'),
 'WHEAT': ('밀','20·10 반등','20일 최저 종가 이탈 시 매수, 10일 최고 종가 돌파 시 매도.','저점 550 아래 545면 매수. 이후 고점 575 위 578이면 매도한다.'),
 'HANGSENG': ('항셍','10·5 반등','10일 최저 종가 이탈 시 매수, 5일 최고 종가 돌파 시 매도.','저점 18,000 아래 17,950이면 매수. 이후 고점 18,300 위 18,350이면 매도한다.'),
 'EURO50': ('유로 50','20·10 반등','20일 최저 종가 이탈 시 매수, 10일 최고 종가 돌파 시 매도. RSI 추가 조건 없음.','저점 4,800 아래 4,770이면 매수. 이후 고점 4,920 위 4,940이면 매도한다.'),
 'PALLADIUM': ('팔라듐','22·15 반등 + 200일선','200일선 위에서 22일 최저 종가 이탈 시 매수. 15일 최고 종가 돌파로만 청산.','200일선 1,000, 저점 1,050일 때 1,040은 매수, 990은 신규 진입 금지. 보유 후 200일선 이탈만으로 팔지 않는다.')
}

US_EXIT = '5거래일 연속 종가가 각일 200일선 아래이고 오늘 종가 < 200일선 × 0.98'

RULES = {
    'NASDAQ100': ('추세: 종가 > 9일선 또는 반등: 직전 80일 최저 종가 이탈', f'추세 종료: {US_EXIT}. 반등 종료: 직전 5일 최고 종가 돌파. 두 전략 모두 종료 시 청산'),
    'SP500': ('추세: 종가 > 9일선 또는 반등: RSI(2) < 25', f'추세 종료: {US_EXIT}. 반등 종료: RSI(2) > 90. 두 전략 모두 종료 시 청산'),
    'RUSSELL2000': ('종가가 9일선과 3거래일 전 종가를 모두 초과', US_EXIT+'이고 종가 < 40일선'),
    'GOLD': ('추세: 종가 > 9일선 또는 반등: RSI(10) < 25', '추세 종료: 3거래일 연속 종가가 각일 200일선 아래이고 오늘 종가 < 200일선 × 0.98. 반등 종료: RSI(10) > 60. 두 전략 모두 종료 시 청산'),
    'COPPER': ('종가 > 10일선', '종가 < 200일선이고 10거래일 수익률 ≤ −5%'),
    'BRENT': ('직전 55일 최고 종가 돌파','직전 20일 최저 종가 이탈'),
    'CORN': ('70일 최고 종가 돌파 상태 유지 중이고 해당 월 10년 평균 수익률 > 0%', '20일 최저 종가 이탈 또는 해당 월 10년 평균 수익률 ≤ 0%'),
    'SOYBEAN': ('해당 월의 과거 10년 평균 수익률 > 0%','해당 월의 과거 10년 평균 수익률 ≤ 0%'),
    'PLATINUM': ('백금/금 비율의 160일 Z 점수 < −1.5','같은 Z 점수 ≥ 0'),
    'WHEAT': ('직전 20일 최저 종가 이탈','직전 10일 최고 종가 돌파'),
    'HANGSENG': ('직전 10일 최저 종가 이탈','직전 5일 최고 종가 돌파'),
    'EURO50': ('직전 20일 최저 종가 이탈','직전 10일 최고 종가 돌파'),
    'PALLADIUM': ('종가 > 200일선이고 직전 22일 최저 종가 이탈','직전 15일 최고 종가 돌파. 200일선은 청산에 사용하지 않음')
}

def state(buy,sell):
    return pd.Series(np.select([sell,buy],[0,1],np.nan),index=buy.index).ffill().fillna(0).astype(bool)

def num(x):
    return f'{x:,.2f}' if np.isfinite(x) else '—'

def seasonal(p, next_date):
    # Each signal uses the month of its execution. The last row needs a calendar assumption.
    monthly=p.groupby(p.index.to_period('M')).last()
    monthly=monthly.reindex(pd.period_range(monthly.index.min(),monthly.index.max()+1,freq='M'))
    returns=monthly.pct_change(fill_method=None)
    scores=returns.groupby(returns.index.month).transform(
        lambda group:group.shift().rolling(10).mean())
    months=p.index[1:].append(pd.DatetimeIndex([next_date])).to_period('M')
    score=pd.Series(scores.reindex(months).values,index=p.index)
    if pd.isna(score.iloc[-1]):
        raise ValueError('계절성 계산에 필요한 10년 월별 종가가 부족합니다.')
    return score,scores

def evaluate(key,data,next_grain=None,*,num=num):
    b=data[key]
    p=b.close
    today=p.index[-1]
    price=p.iat[-1]
    checks=[]
    parts={}
    notes=[]
    def ma(n):return p.rolling(n).mean()
    def high(n):return p>p.shift().rolling(n).max()
    def low(n):return p<p.shift().rolling(n).min()
    def check(label,ok,info):
        checks.append((label,bool(ok),info))
    def level(op,value):
        return f'{op} {num(value)} ({(value/price-1)*100:+.2f}%)'
    def cross(n):
        # Next close > next SMA(n) iff it exceeds the mean of the preceding n-1 closes.
        return p.iloc[-(n-1):].mean()
    def band(n,up):
        return p.iloc[-n:].max() if up else p.iloc[-n:].min()
    def channel(n,k,breakout=False,gate=False):
        enter,leave=(high(n),low(k)) if breakout else (low(n),high(k))
        if gate:
            enter &= p>ma(200)
        active=state(enter,leave)
        for size,up,kind in [(n,breakout,'buy'),(k,not breakout,'sell')]:
            limit=p.iloc[-size-1:-1].max() if up else p.iloc[-size-1:-1].min()
            check(('반등 ' if key=='NASDAQ100' else '')+('매수' if kind=='buy' else '청산')+f' · 직전 {size}일 '+('최고 종가 돌파' if up else '최저 종가 이탈'),
                  price>limit if up else price<limit,level('>' if up else '<',limit))
        if gate:check('매수 · 200일선 위',price>ma(200).iat[-1],level('>',ma(200).iat[-1]))
        if active.iat[-1]:
            line=level('<' if breakout else '>',band(k,not breakout))
        else:
            line=level('>' if breakout else '<',band(n,breakout))
            if gate:
                line=level('>',cross(200))+' 및 '+line
                if cross(200)>=band(n,False): line='범위 없음 · '+line
        return active,line

    if key in ('NASDAQ100','SP500','RUSSELL2000','GOLD'):
        m=ma(200)
        n=3 if key=='GOLD' else 5
        under=p<m
        streak=int(under.iloc[::-1].cumprod().sum())
        enter=(p>ma(9))&m.notna()
        leave=(under.rolling(n).sum()==n)&(p<.98*m)
        check('추세 진입 · 9일선 위',enter.iat[-1],level('>',ma(9).iat[-1]))
        check('추세 청산 · 200일선 연속 이탈',streak>=n,f'{streak}일 / 필요 {n}일 · 200일선 {num(m.iat[-1])}'+(f' · 최소 {n-streak}일 더 필요' if streak<n else ''))
        check('추세 청산 · 200일선의 98% 미만',price<.98*m.iat[-1],level('<',.98*m.iat[-1]))
        trigger=.98*p.iloc[-199:].sum()/(200-.98)
        entry=cross(9)
        if key=='RUSSELL2000':
            enter &= p>p.shift(3)
            leave &= p<ma(40)
            check('진입 · 3일 전 초과',price>p.iat[-4],level('>',p.iat[-4]))
            check('청산 · 40일선 아래',price<ma(40).iat[-1],level('<',ma(40).iat[-1]))
            entry=max(entry,p.iat[-3])
            trigger=min(trigger,cross(40))
        trend=state(enter,leave)
        parts['추세']=trend
        if trend.iat[-1]:
            line=level('<',trigger) if streak>=n-1 else f'이탈 최소 {n-streak}일 더 필요'
        else:
            line=level('>',entry)
            if streak>=n-1 and entry<trigger: line=level('≥',trigger)
        active=trend
        second=None
        if key=='NASDAQ100':
            second,other=channel(80,5)
        elif key in ('SP500','GOLD'):
            length,cut=(2,90) if key=='SP500' else (10,60)
            change=p.diff()
            gain=change.clip(lower=0).ewm(alpha=1/length,adjust=False).mean()
            loss=(-change).clip(lower=0).ewm(alpha=1/length,adjust=False).mean()
            rsi=100*gain/(gain+loss)
            second=state(rsi<25,rsi>cut)
            check(f'반등 매수 · RSI({length}) < 25',rsi.iat[-1]<25,f'현재 {rsi.iat[-1]:.2f}')
            check(f'반등 청산 · RSI({length}) > {cut}',rsi.iat[-1]>cut,f'현재 {rsi.iat[-1]:.2f}')
            a=second.iat[-1]
            ratio=(cut/(100-cut)) if a else 1/3
            gap=(length-1)*(loss.iat[-1]*ratio-gain.iat[-1])
            other=level('>' if a else '<',price+(gap if gap>=0 else gap/ratio))
        if second is not None:
            parts['반등']=second
            active=trend|second
            notes.append('추세와 반등 중 하나라도 켜져 있으면 보유한다. 각 기준은 해당 부분의 전환선이며 실제 청산에는 두 부분이 모두 꺼져야 한다.')
            if not active.iat[-1]:line='추세 '+line+' 또는 반등 '+other
            elif trend.iat[-1] and second.iat[-1]:line='추세 '+line+' 및 반등 '+other
            elif trend.iat[-1]:
                line='추세 '+line+' · 반등 진입 제외'
                notes.append('다음 종가에서 반등이 '+other+' 조건으로 켜지면 추세가 종료돼도 보유한다.')
            else:
                line='반등 '+other+' · 추세 진입 제외'
                notes.append('다음 종가에서 추세가 '+(level('>',entry) if streak<n-1 or entry>=trigger else level('≥',trigger))+' 조건으로 켜지면 반등이 종료돼도 보유한다.')
    elif key=='COPPER':
        m=ma(200)
        active=state(p>ma(10),(p<m)&(p<=.95*p.shift(10)))
        check('매수 · 10일선 위',price>ma(10).iat[-1],level('>',ma(10).iat[-1]))
        check('매도 · 200일선 아래',price<m.iat[-1],level('<',m.iat[-1]))
        check('매도 · 10일 수익률 ≤ −5%',price<=.95*p.iat[-11],f'{price/p.iat[-11]-1:+.2%} · '+level('≤',.95*p.iat[-11]))
        line=level('<',cross(200))+' 및 '+level('≤',.95*p.iat[-10]) if active.iat[-1] else level('>',cross(10))+' · 청산 조건 제외'
    elif key in ('CORN','SOYBEAN'):
        day=pd.Timestamp(next_grain) if next_grain else today+pd.offsets.BDay()
        if day<=today:raise ValueError('다음 곡물 거래일은 마지막 일봉 이후여야 합니다.')
        score,scores=seasonal(p,day)
        active=score>0
        parts['계절성']=active
        period=day.to_period('M')
        check(f'{period} 계절성 양수',active.iat[-1],f'10년 평균 {score.iat[-1]:+.2%}')
        notes.append('적용 월은 '+day.strftime('%Y-%m-%d')+(' 지정일 기준.' if next_grain else ' 기준 추정(다음 평일). 월말 휴장 시 다음 곡물 거래일을 지정해 다시 실행한다.'))
        following=scores.get(period+1,np.nan)
        if np.isfinite(following):notes.append(f'다음 달({period+1}) 예상 평균 {following:+.2%}.')
        line='가격 조건 없음 · 월초에만 전환'
        if key=='CORN':
            breakout,target=channel(70,20,True)
            parts['가격 돌파']=breakout
            active=active & breakout
            line=('가격 '+target+' 또는 계절성 해제' if active.iat[-1] else
                  '계절성 양수 전환 필요 · 돌파 유지 중' if breakout.iat[-1] else '가격 '+target+' 및 계절성 양수')
            notes.append('계절성이 꺼져도 가격 돌파 상태는 독립적으로 유지한다. 월이 바뀌면 다시 돌파하지 않아도 진입할 수 있다.')
    elif key=='PLATINUM':
        g=data['GOLD'].close
        ratio=p/g.reindex(p.index,method='ffill')
        z=(ratio-ratio.rolling(160).mean())/ratio.rolling(160).std()
        active=state(z<-1.5,z>=0)
        check('매수 · Z < −1.5',z.iat[-1]<-1.5,f'현재 Z {z.iat[-1]:.4f}')
        check('청산 · Z ≥ 0',z.iat[-1]>=0,f'현재 Z {z.iat[-1]:.4f} · 백금/금 {ratio.iat[-1]:.5f}')
        tail=ratio.iloc[-159:]
        # Solve the rolling sample z-score including the new ratio.
        boundary=tail.mean() if active.iat[-1] else tail.mean()-1.5*tail.std()*np.sqrt(158*160**2/(159*(159**2-160*1.5**2)))
        gold=g.loc[:today]
        line='비율 '+('≥' if active.iat[-1] else '<')+f' {boundary:.6f} · 금 고정 시 {num(boundary*gold.iat[-1])}'
        notes.append(f'금 기준 {gold.index[-1]:%Y-%m-%d} 종가 {num(gold.iat[-1])}. 다음 금 종가에 따라 백금 기준가도 변한다.')
    else:
        n,k={'BRENT':(55,20),'WHEAT':(20,10),'HANGSENG':(10,5),'EURO50':(20,10),'PALLADIUM':(22,15)}[key]
        active,line=channel(n,k,key=='BRENT',key=='PALLADIUM')
    return active.astype(int),parts,checks,line,notes

def condition_groups(key, checks, parts):
    """Separate the current bar tests from latched positions."""
    buys, exits = [], []
    for label,ok,value in checks:
        if '계절성' in label:
            buys.append((label,ok,value))
            exits.append((label.replace('양수','0 이하'),None if ok is None else not ok,value))
            continue
        group,_,title=label.partition(' · ')
        prefix='반등 · ' if '반등' in group else '추세 · ' if '추세' in group else ''
        item=(prefix+(title or label),ok,value)
        if '청산' in group or '매도' in group:
            exits.append(item)
        elif key=='CORN':
            flag=parts['가격 돌파']
            since=flag.index[flag.ne(flag.shift())][-1]
            note=f'{since:%Y-%m-%d} 돌파 후 유지 중' if flag.iat[-1] else '돌파 대기'
            buys.append(('70일 최고 종가 돌파 상태',bool(flag.iat[-1]),note+' · 당일 기준 '+value))
        else:
            buys.append(item)
    return buys,exits

def recent_reasons(key,data,formatter=num,next_grain=None):
    """Replay each last entry and exit through its own signal date."""
    frame=data[key]
    t=evaluate(key,data,next_grain,num=formatter)[0]
    records=[]
    for change in (1,-1):
        matches=np.flatnonzero(t.diff().to_numpy()==change)
        if not len(matches):
            continue
        i=int(matches[-1])
        if i<2:
            continue
        cutoff=frame.index[i]
        local={**data,key:frame.iloc[:i+1]}
        next_day=frame.index[i+1] if i+1<len(frame) else next_grain
        _,parts,checks,_,_=evaluate(key,local,next_day,num=formatter)
        group=condition_groups(key,checks,parts)[0 if change==1 else 1]
        why=[]
        if '반등' in parts:
            for part in ('추세','반등'):
                if int(parts[part].iat[-1])-int(parts[part].iat[-2])==change:
                    why.extend(f'{label} {value}' for label,ok,value in group if ok and label.startswith(part))
                elif change==-1:
                    why.append(part+' 이미 미보유')
        else:
            why=[f'{label} {value}' for label,ok,value in group if ok]
        if why:
            records.append((cutoff,('매수' if change==1 else '청산'),formatter(frame.close.iat[i]),' / '.join(why)))
    return sorted(records,reverse=True)

def explain(key,checks,parts,status,price,line,records):
    groups=condition_groups(key,checks,parts)
    held=status in ('보유','매수','목표 보유')
    uncertain=status in ('계절성 필요','이력 부족')
    focus='판정 보류' if uncertain else ('다음 청산' if held else '다음 매수')
    blocks=[]
    for i in ([1,0] if held else [0,1]):
        heading='청산' if i else '매수'
        items=[]
        for label,ok,value in groups[i]:
            mark='확인 필요' if ok is None else '충족' if ok else '미충족'
            color='#186450' if ok else '#91520c'
            items.append(f'<div style="margin:7px 0"><b style="color:{color}">[{mark}]</b> {escape(label)}<br><span style="color:#465b70">{escape(value)}</span></div>')
        blocks.append(f'<section style="flex:1 1 280px;border:1px solid #cad9e3;border-radius:10px;padding:14px;background:white;color:#183347"><b>{heading} 조건</b><p>{escape(RULES[key][i])}</p>'+''.join(items)+'</section>')
    if uncertain:
        message='확인할 수 없는 조건은 충족으로 처리하지 않습니다.'
    elif '반등' in parts:
        if held:
            message='아직 보유 중인 전략: '+', '.join(k for k,v in parts.items() if v.iat[-1])+'. 두 전략이 모두 미보유가 되어야 청산합니다.'
        else:
            message='추세와 반등 모두 미보유입니다. 추세 또는 반등 중 하나가 진입하면 매수합니다.'
        if groups[0][0][1] and all(ok for _,ok,_ in groups[1][:-1]):
            message+=' 9일선 조건은 충족했지만 추세 청산 조건도 맞아 추세 매수는 차단됐습니다.'
    else:
        pending=[label for label,ok,_ in groups[int(held)] if not ok]
        message='추가로 필요한 조건: '+(' 또는 ' if key=='CORN' and held else ' 및 ').join(pending) if pending else '조건이 겹치면 청산을 우선합니다.'
        if not held and all(ok for _,ok,_ in groups[0]) and all(ok for _,ok,_ in groups[1]):
            message='매수 요건도 충족했지만 청산이 우선이므로 매수하지 않습니다.'
    history=''.join(f'<p><b>{day:%Y-%m-%d} 최근 {side} · 종가 {close}</b><br>{escape(reason)}</p>' for day,side,close,reason in records)
    return (f'<div style="color:#173445;background:#e7f4f1;padding:14px;border-radius:10px;margin:10px 0"><b>{focus} · 기준 종가 {price}</b><br>{escape(message)}<br>다음 일봉 기준　{escape(line)}</div>'
            +'<div style="display:flex;flex-wrap:wrap;gap:12px">'+''.join(blocks)+'</div>'
            +('<h4>실제 신호 발생일의 충족 근거</h4>'+history if history else ''))
