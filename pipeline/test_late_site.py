#!/usr/bin/env python3
"""하루 앞 기준일 받기 시험(12/10 O-etf-빈4곳) — 네트워크 없이. python3 pipeline/test_late_site.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources as S, collect_active_etf as C, registry as R

PAGE = '<input data-target="maxBaseDate" value="%s">'
GRID = '<table><tr><td>1</td><td>US0378331005</td><td>APPLE</td><td>10</td><td>100</td><td>5.0</td></tr></table>'
calls = []


def fake_http(url, *a, **k):
    calls.append(url)
    if '/fund/' in url and 'holdings' not in url:
        return (PAGE % fake_http.base).encode()
    return GRID.encode()


def run(base, day, house='HANARO'):
    fake_http.base = base
    calls.clear()
    S.http = fake_http
    R.source_of = lambda code: (house, 'X1')
    C.SITE_HOUSES = [house]
    S.FETCH[house] = S.FETCH['HANARO']
    return C.site_grid('461340', day)


ok = 0
# 홈페이지 기준일 + 1일 = 거래일(12/28 거래소 표와 대조). 요청하는 날짜는 거래일 − 1일
# 1) 그날 표 → 그날로
g = run('2026.12.09', '2026-12-10'); assert g and g[0]['TRD_DT'] == '2026-12-10', g; assert 'baseDate=2026.12.09' in calls[-1]; ok += 1
# 2) 바로 앞 거래일 표 → 하루 앞 날짜로 받음
g = run('2026.12.08', '2026-12-10'); assert g and g[0]['TRD_DT'] == '2026-12-09' and g[0]['SRC'] == 'site', g; assert 'baseDate=2026.12.08' in calls[-1]; ok += 1
# 3) 월요일 표는 기준일이 일요일(12/28에 본 꼴), 앞 거래일은 금요일
g = run('2026.12.06', '2026-12-07'); assert g and g[0]['TRD_DT'] == '2026-12-07', g
g = run('2026.12.03', '2026-12-07'); assert g and g[0]['TRD_DT'] == '2026-12-04', g; ok += 1
# 4) 이틀 넘게 묵음 → 버림(다음 길로)
g = run('2026.12.07', '2026-12-10'); assert g == [], g; ok += 1
# 5) 휴장일 건너뛰기
C.KR_CLOSED.add('2026-12-09'); g = run('2026.12.07', '2026-12-10'); assert g and g[0]['TRD_DT'] == '2026-12-08', g; C.KR_CLOSED.clear(); ok += 1
# 6) 허락 안 한 집은 버림
C.SITE_LATE_OK.discard('PLUS'); g = run('2026.12.08', '2026-12-10', house='PLUS'); assert g == [], g; ok += 1
# 7) 기준일 없음 → 빈 목록
fake_http.base = ''
S.http = lambda url, *a, **k: b'<html></html>'
assert S.hanaro_pdf('X1', '20261210') == (None, []); ok += 1
print('하루 앞 기준일 시험 %d/7 통과' % ok)
