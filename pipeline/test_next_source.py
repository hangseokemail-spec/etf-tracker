#!/usr/bin/env python3
"""다음 길(FunETF → 거래소) 시험 — 네트워크 없이. python3 pipeline/test_next_source.py"""
import json, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources as S, us_changes as U, collect_active_etf as C
S.time.sleep = lambda s: None
FU = [dict(grpItmNo='CASH00000001', citmNm='설정현금액', icuStkc=1, evAmt=1000, evP=100),
      dict(grpItmNo='US67066G1040', citmNm='엔비디아/NVIDIA Corp', icuStkc=891.9, evAmt=90, evP=9.05)]
KR = dict(output=[dict(COMPST_ISU_CD='US67066G1040', COMPST_ISU_NM='NVIDIA CORP', COMPST_ISU_CU1_SHRS='891.90', COMPST_AMT='-', COMPST_RTO='-'),
                  dict(COMPST_ISU_CD='KRD010010001', COMPST_ISU_NM='원화현금', COMPST_ISU_CU1_SHRS='-', COMPST_AMT='17,931,054', COMPST_RTO='-'),
                  dict(COMPST_ISU_CD='CASH00000001', COMPST_ISU_NM='설정현금액', COMPST_ISU_CU1_SHRS='-', COMPST_AMT='1,853,522,980', COMPST_RTO='-')])


def web(fu, kr):
    seq = list(kr) if isinstance(kr, list) else [kr]

    def http(url, *a, **k):
        v = fu if 'funetf' in url else (seq.pop(0) if len(seq) > 1 else seq[0])
        if isinstance(v, Exception):
            raise v
        return v.encode() if isinstance(v, str) else json.dumps(v).encode()
    S.http = http


no = urllib.error.URLError('막힘')
web(FU, KR); r = U.next_rows('461340', '2026-12-28')
assert [x['SRC'] for x in r] == ['funetf'] and r[0]['STK_NM_KOR'] == 'NVIDIA Corp' and r[0]['ETF_WEIGHT'] == 9.05 and '서로 같음' in U.next_rows.last
web(no, KR); r = U.next_rows('461340', '2026-12-28')
assert len(r) == 2 and r[0]['SRC'] == 'krx' and r[0]['CU_KRW'] == 1853522980 and r[1]['AGMT_STK_CNT'] == 17931054
web(no, ['<html>에러페이지', '<html>에러페이지', KR]); assert len(U.next_rows('461340', '2026-12-28')) == 2   # 거래소 에러 페이지는 다시
web([dict(FU[1], icuStkc=500)], KR); assert U.next_rows('461340', '2026-12-28')[0]['SRC'] == 'krx' and '서로 다름' in U.next_rows.last
web([], dict(output=[])); assert U.next_rows('461340', '2026-12-29') == []
web(no, no); assert U.next_rows('461340', '2026-12-28') == [] and '거래소 실패' in U.next_rows.last
# 자국 상장 보통주는 이름이 비슷한 미국 종목으로 맞추지 않는다
M = C.Matcher([dict(ticker='APA', kor='APA', eng='APA CORP', stype='2', exch='NAS', price=20.0), dict(ticker='NVDA', kor='엔비디아', eng='NVIDIA CORP', stype='2', exch='NAS', price=1.0)], {})
assert M.match('APA GROUP', 'AU000000APA1')[0] == 'NON_US' and M.match('NVIDIA CORP', 'US67066G1040')[1]['ticker'] == 'NVDA'
print('다음 길 시험 7/7 통과')
