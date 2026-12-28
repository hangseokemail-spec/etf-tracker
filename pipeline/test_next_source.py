#!/usr/bin/env python3
"""다음 길(FunETF → ETFro) 시험 — 네트워크 없이. python3 pipeline/test_next_source.py"""
import json, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources as S, us_changes as U, collect_active_etf as C
S.time.sleep = lambda s: None
FU = [dict(grpItmNo='CASH00000001', citmNm='설정현금액', icuStkc=1, evAmt=1000, evP=100),
      dict(grpItmNo='US67066G1040', citmNm='엔비디아/NVIDIA Corp', icuStkc=891.9, evAmt=90, evP=9.05)]
RO = dict(quote=dict(nav=37122.43, cu_unit=50000), holdings=dict(as_of=20261228, items=[
    dict(name='NVIDIA CORP', code='NVDA', market='해외(나스닥)', evaluation_price=167710801.0, unit1_cu_stocks=891.9, weight_pct=9.137),
    dict(name='BERKSHIRE HATHAWAY INC-CL B', code='BRK.B', market='해외(뉴욕)', evaluation_price=None, unit1_cu_stocks=3.0)]))
ALIEN = dict(quote={}, holdings=dict(as_of=20261228, items=[dict(name='SAAB AB-B', code='SE0021921269', market='해외', unit1_cu_stocks=2),
    dict(name='ALIBABA GROUP HOLDING LTD', code='9988', market='해외(홍콩)', unit1_cu_stocks=5), dict(name='삼성전기', code='009150', market='국내(코스피)', unit1_cu_stocks=7)]))


def web(fu, ro):
    def http(url, *a, **k):
        assert 'krx.co.kr' not in url      # 거래소 사이트는 자동 수집 금지
        v = fu if 'funetf' in url else ro
        if isinstance(v, Exception):
            raise v
        return json.dumps(v).encode()
    S.http = http


no = urllib.error.URLError('막힘')
web(FU, dict(RO, holdings=dict(as_of=20261228, items=RO['holdings']['items'][:1]))); r = U.next_rows('461340', '2026-12-28')
assert [x['SRC'] for x in r] == ['funetf'] and r[0]['STK_NM_KOR'] == 'NVIDIA Corp' and r[0]['ETF_WEIGHT'] == 9.05 and '서로 같음' in U.next_rows.last
web(FU, RO); assert U.next_rows('461340', '2026-12-28')[0]['SRC'] == 'funetf' and '서로 다름' in U.next_rows.last
web(no, RO); r = U.next_rows('461340', '2026-12-28')
assert [(x['SRC'], x['TICKER'], x['ETF_WEIGHT']) for x in r] == [('etfro', 'NVDA', 9.036), ('etfro', 'BRK/B', None)]
assert U.next_rows('461340', '2026-12-29') == []      # 가장 최근 표가 그날 것이 아니면 쓰지 않는다
web([], ALIEN); assert [(x['TICKER'], x['ISIN']) for x in U.next_rows('461340', '2026-12-28')] == [('SE0021921269', 'SE0021921269'), ('9988 HK', ''), ('009150', '')]
web(no, no); assert U.next_rows('461340', '2026-12-28') == [] and 'ETFro 실패' in U.next_rows.last
# 자국 상장 보통주는 이름이 비슷한 미국 종목으로 맞추지 않는다
M = C.Matcher([dict(ticker='APA', kor='APA', eng='APA CORP', stype='2', exch='NAS', price=20.0), dict(ticker='NVDA', kor='엔비디아', eng='NVIDIA CORP', stype='2', exch='NAS', price=1.0)], {})
assert M.match('APA GROUP', 'AU000000APA1')[0] == 'NON_US' and M.match('NVIDIA CORP', 'US67066G1040')[1]['ticker'] == 'NVDA'
assert M.match('APA GROUP', '1234 HK', 'etfro')[0] == 'NON_US'
# 이름만 있는 표에서 다른 상장·주식 종류로 잘못 맞은 줄
assert U.true_listing('426020', 'BRK/A', 'BERKSHIRE HATHAWAY INC-CL B') == 'BRK/B' and U.true_listing('0271B0', 'BABA', 'ALIBABA GROUP HOLDING LTD') is None
assert U.true_listing('0271B0', 'BABA', 'ALIBABA GROUP-SP ADR') == 'BABA' and U.true_listing('495940', 'GOOG', 'ALPHABET INC-CL C') == 'GOOG'
assert U.true_listing('0271B0', 'TME', 'TENCENT MUSIC ENT - CLASS A') is None and U.true_listing('495940', 'GOOG', 'ALPHABET INC') == 'GOOGL'
assert U.true_listing('461340', 'BABA', 'ALIBABA') == 'BABA'
st = {'0166T0': dict(prev=dict(h={'FOX': [2.0, 1.0, 'x'], 'TME': [1.0, 1.0, 'y']}), cur=dict(h={'FOX': [3.0, 1.5, 'x'], 'FOXA': [1.0, .5, '폭스 A']}))}
assert U.fix_state(st) == 3 and st['0166T0']['prev']['h'] == {'FOXA': [2.0, 1.0, '폭스 A']} and st['0166T0']['cur']['h'] == {'FOXA': [4.0, 2.0, '폭스 A']}
assert U.fix_state(st) == 0
print('다음 길 시험 8/8 통과')
