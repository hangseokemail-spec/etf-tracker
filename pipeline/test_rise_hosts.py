#!/usr/bin/env python3
"""RISE 두 번째 호스트 시험(12/10 O-etf-빈4곳) — 네트워크 없이. python3 pipeline/test_rise_hosts.py"""
import json, os, sys, urllib.error
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources as S

BODY = json.dumps({'base_dt': '20261210', 'items': [
    {'item_cd': 'US0378331005', 'item_nm': 'APPLE', 'shares': '10', 'vamt': '1000', 'ratio': '5.0'},
    {'item_cd': 'CASH00000001', 'item_nm': '현금', 'shares': '1', 'vamt': '1', 'ratio': '0.1'}]}).encode()
calls = []


def fake(plan):
    def http(url, *a, **k):
        calls.append(url)
        r = plan(url)
        if isinstance(r, Exception):
            raise r
        return r
    return http


ok = 0
# 1) kbam 정상 → kbam 한 번으로 끝
calls.clear(); S.http = fake(lambda u: BODY)
e, rows = S.rise_pdf('44K3', '20261210'); assert e == '20261210' and len(rows) == 1 and rows[0]['i'] == 'US0378331005', rows
assert len(calls) == 1 and 'kbam.co.kr' in calls[0]; ok += 1
# 2) kbam 시간 초과 → riseetf.co.kr에서 받음
calls.clear(); S.http = fake(lambda u: urllib.error.URLError('timed out') if 'kbam' in u else BODY)
e, rows = S.rise_pdf('44K3', '20261210'); assert len(rows) == 1 and 'riseetf.co.kr/api/products/etfs/44K3/holdings?base_dt=20261210' in calls[-1], calls; ok += 1
# 3) 둘째 호스트가 HTML(형식 아님) → 예외(예전처럼 집 컴퓨터·WiseReport로)
calls.clear(); S.http = fake(lambda u: urllib.error.URLError('timed out') if 'kbam' in u else b'<html></html>')
try:
    S.rise_pdf('44K3', '20261210'); raise SystemExit('예외가 나야 함')
except ValueError:
    ok += 1
# 4) fetch는 RuntimeError로 감싼다(자료 없음과 구분)
S.time.sleep = lambda s: None
try:
    S.fetch('RISE', '44K3', '20261210', retries=1); raise SystemExit('RuntimeError가 나야 함')
except RuntimeError:
    ok += 1
# 5) 429는 다음 호스트로 넘기지 않고 그대로(기다렸다 다시)
calls.clear(); S.http = fake(lambda u: S.Throttled(u))
try:
    S.rise_pdf('44K3', '20261210'); raise SystemExit('Throttled가 나야 함')
except S.Throttled:
    assert len(calls) == 1; ok += 1
print('RISE 두 호스트 시험 %d/5 통과' % ok)
