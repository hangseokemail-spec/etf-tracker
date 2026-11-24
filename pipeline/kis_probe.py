"""한투 API 시험 — 어떤 값이 실제로 나오는지 확인해 probe/kis_probe.md 로 남긴다.

공개 저장소라 키·토큰은 절대 쓰지 않고, 시장 정보(CU 좌수, 상장좌수, 필드 이름 등)만 적는다.
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from kis import KIS, num  # noqa: E402

ETFS = ['426030', '0015B0', '0127P0', '483320', '441640', '0060H0']
STOCKS = [('NAS', 'NVDA'), ('NYS', 'BE'), ('NAS', 'LITE')]


def out1(d):
    o = (d or {}).get('output') or (d or {}).get('output1') or {}
    return o[0] if isinstance(o, list) and o else (o if isinstance(o, dict) else {})


def main():
    k = KIS()
    lines = ['# 한투 API 시험 결과', '', '실행: %s (KST)' % datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M'), '']
    if not k.ok:
        lines.append('KIS_APP_KEY / KIS_APP_SECRET 시크릿이 없어요.')
        return lines
    try:
        k.auth()
        lines.append('- 인증: 성공 (%s)' % ('실전' if k.env == 'prod' else '모의'))
    except Exception as e:
        lines.append('- 인증: 실패 (%s)' % type(e).__name__)
        return lines

    lines += ['', '## 1. ETF 현재가 (FHPST02400000) — CU 좌수·상장좌수·NAV', '',
              '| 코드 | CU 좌수 | 상장좌수 | 유통좌수 | NAV | 순자산총액 | 구성종목수 | LP보유율 |', '|---|---|---|---|---|---|---|---|']
    for c in ETFS:
        o = out1(k.etf_price(c))
        lines.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (c, o.get('etf_cu_unit_scrt_cnt'), o.get('lstn_stcn'), o.get('etf_crcl_stcn'),
                                                             o.get('nav'), o.get('etf_ntas_ttam'), o.get('etf_cnfg_issu_cnt'), o.get('lp_hldn_rate')))
    if ETFS:
        o = out1(k.etf_price(ETFS[0]))
        lines += ['', '응답 필드: ' + ', '.join(sorted(o.keys()))]

    lines += ['', '## 2. ETF 구성종목시세 (FHKST121600C0) — 해외 종목이 나오나', '']
    for c in ['426030', '483320']:
        d = k.etf_components(c) or {}
        o2 = d.get('output2') or []
        o1 = d.get('output1') or {}
        if isinstance(o1, list):
            o1 = o1[0] if o1 else {}
        lines.append('### %s: output2 %d행, output1 CU=%s 구성종목수=%s' % (c, len(o2), o1.get('etf_cu_unit_scrt_cnt'), o1.get('etf_cnfg_issu_cnt')))
        if o2:
            lines.append('필드: ' + ', '.join(sorted(o2[0].keys())))
            lines += ['', '| 코드 | 종목명 | 비중 | 평가금액 |', '|---|---|---|---|']
            for r in o2[:12]:
                lines.append('| %s | %s | %s | %s |' % (r.get('stck_shrn_iscd'), r.get('hts_kor_isnm'), r.get('etf_cnfg_issu_rlim'), r.get('etf_vltn_amt')))
        lines.append('')

    lines += ['## 3. 해외주식 기간별시세 (HHDFS76240000) — 일별 종가', '']
    for ex, s in STOCKS:
        d = k.us_daily(ex, s) or {}
        o2 = d.get('output2') or []
        lines.append('- %s: %d일치, 최근 %s' % (s, len(o2), ', '.join('%s %s' % (r.get('xymd'), r.get('clos')) for r in o2[:3])))

    lines += ['', '## 4. 해외주식 현재가상세 (HHDFS76200200) — 업종·시총·PER', '']
    for ex, s in STOCKS:
        o = out1(k.us_detail(ex, s))
        lines.append('- %s: 업종 %s / 시총 %s / PER %s / 상장주수 %s' % (s, o.get('e_icod'), o.get('tomv'), o.get('perx'), o.get('shar')))

    lines += ['', '## 5. 해외주식 기간별권리조회 (CTRGT011R) — 최근 60일 액면분할·병합', '']
    end = datetime.date.today()
    d = k.us_rights((end - datetime.timedelta(days=60)).strftime('%Y%m%d'), end.strftime('%Y%m%d')) or {}
    o = d.get('output') or d.get('output1') or []
    splits = [r for r in o if str(r.get('rght_type_cd')) in ('14', '15')]
    lines.append('- 전체 %d건, 액면분할·병합 %d건' % (len(o), len(splits)))
    for r in splits[:10]:
        lines.append('  - %s %s 유형%s 현지기준일 %s 주식배정비율 %s' % (r.get('pdno'), r.get('prdt_name'), r.get('rght_type_cd'), r.get('acpl_bass_dt'), r.get('stck_alct_rt')))

    lines += ['', '---', '호출 %d건, 오류 %d건' % (k.calls, len(k.errors))]
    for e in k.errors[:10]:
        lines.append('- ' + e)
    return lines


if __name__ == '__main__':
    lines = main()
    os.makedirs('probe', exist_ok=True)
    with open('probe/kis_probe.md', 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(str(x) for x in lines) + '\n')
    print('kis_probe.md 줄 수', len(lines))
