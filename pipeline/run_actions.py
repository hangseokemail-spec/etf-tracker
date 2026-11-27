"""매일 수집 — 깃허브 액션에서 돈다.

1) WiseReport 기준일 확인 → 새 PDF가 없으면 수익률·사이트만 새로 (--force 로 강제 수집)
2) collect_active_etf.py 로 국내·해외 주식형 액티브 ETF 구성종목 수집
3) 한투 API(있으면): ETF CU 좌수·상장좌수·NAV를 추정값 대신 사용
4) 직전 상태와 비교해 매매 추정 (1좌당 보유 수량 변화)
5) 모두 SITE_PASSWORD 로 잠가서 저장
   data/state.json  직전 상태     data/trades.json  매매 누적
   data/series.json 운용사 비중 시계열   data/daily/<날짜>.json  그날 원본
   site/data.json   웹앱이 여는 묶음
공개 저장소라 로그에는 개수만 찍는다.
"""
import argparse
import csv
import json
import datetime
import glob
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402
import returns as RT  # noqa: E402
import bq  # noqa: E402
import ai as AI  # noqa: E402
import hist_merge  # noqa: E402
from kis import KIS, num  # noqa: E402

PROBE = ['426030', '0015B0', '0127P0']
MIN_W = 0.05            # 웹앱·합의 계산에 쓰는 최소 비중(%)
CU_JUMP = 0.15          # 공통 종목 수량비 중앙값이 1±15% 밖이면 CU 변경으로 보고 보정
CA_QTY, CA_W = 0.30, 0.12
KEEP_TRADE_DAYS = 120
KEEP_SERIES = 400
KST = datetime.timezone(datetime.timedelta(hours=9))


def P(*a):
    return os.path.join(ROOT, *a)


def rd(p):
    with open(p, encoding='utf-8') as f:
        return list(csv.DictReader(f))


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def wise_date(code):
    """WiseReport 기준일(안 닿으면 None — 확인만 하는 단계라 멈추지 않음)."""
    for i in range(3):
        try:
            req = urllib.request.Request('https://navercomp.wisereport.co.kr/v2/ETF/index.aspx?cmp_cd=' + code,
                                         headers={'User-Agent': 'Mozilla/5.0 (personal research; daily once)'})
            html = urllib.request.urlopen(req, timeout=40).read().decode('utf-8', 'ignore')
            m = re.search(r'"TRD_DT":"(\d{4}-\d{2}-\d{2})"', html)
            return m.group(1) if m else None
        except Exception:
            time.sleep(10 * (i + 1))
    print('WiseReport 확인 실패:', code)
    return None


def target_day():
    """보유를 받을 날: 평일 16시 지나면 오늘(장 마감 뒤), 아니면 직전 평일. 휴장일이면 홈페이지에 그날 자료가 없어 WiseReport로 넘어간다."""
    now = datetime.datetime.now(KST)
    d = now.date() if (now.weekday() < 5 and now.hour >= 16) else now.date() - datetime.timedelta(days=1)
    while d.weekday() >= 5:
        d -= datetime.timedelta(days=1)
    return d.isoformat()


def site_has(day):
    """운용사 홈페이지(ACE)에 그날 보유가 올라왔나."""
    import registry as REG
    import sources as SRC
    for code in ('0127P0', '0118Z0'):
        try:
            echo, rows = SRC.fetch('ACE', REG.source_of(code)[1], day.replace('-', ''), retries=2)
            if rows:
                return True
        except RuntimeError:
            pass
    return False


def kr_has(pw, day, codes):
    """한국 서버가 보낸 그날 보유(data/hist)가 이 ETF들 중 하나라도 있나."""
    d = day.replace('-', '')
    for c in codes:
        h = vault.load(P('data', 'hist', c + '.json'), pw, None) or {}
        if d in (h.get('days') or {}):
            return True
    return False


def prev_snapshot(pw, D):
    """D 바로 전 수집일의 보유(같은 날 다시 수집할 때 매매 비교용)."""
    days = sorted(os.path.basename(x)[:10] for x in glob.glob(P('data', 'daily', '*.json')))
    days = [d for d in days if d < D]
    if not days:
        return None
    day = vault.load(P('data', 'daily', '%s.json' % days[-1]), pw, None)
    if not day:
        return None
    E = day['etf']
    return dict(date=days[-1], etfs=E, positions=positions(day['pdf'], {e['etf_code'] for e in E if e.get('strategy') == '주식'}))


def output(**kw):
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as fh:
            for k, v in kw.items():
                fh.write('%s=%s\n' % (k, v))


# ---------- 한투 API 보강 ----------
def kis_open():
    k = KIS()
    if not k.ok:
        return None, 'KIS 키 없음'
    try:
        k.auth()
    except Exception as e:
        return None, 'KIS 인증 실패(%s)' % type(e).__name__
    return k, ''


def kis_enrich(k, E, F):
    if not k:
        return '추정값 사용'
    fx = f(E[0]['fx_usdkrw']) if E else None
    used = 0
    for e in E:
        d = k.etf_price(e['etf_code']) or {}
        o = d.get('output') or {}
        if isinstance(o, list):
            o = o[0] if o else {}
        cu, shares, nav = num(o.get('etf_cu_unit_scrt_cnt')), num(o.get('lstn_stcn')), num(o.get('nav'))
        e['cu_est'] = e.get('cu_size_est')
        if cu and cu > 0:
            e['cu_size_est'], e['cu_src'] = str(int(cu)), 'KIS'
            used += 1
        else:
            e['cu_src'] = '추정'
        if shares and shares > 0:
            e['shares'] = shares
        if nav and nav > 0 and not f(e.get('nav_per_share_krw')):
            e['nav_per_share_krw'] = str(nav)
    # 정확한 CU로 비중 다시 계산
    by = {}
    for r in F:
        by.setdefault(r['etf_code'], []).append(r)
    for e in E:
        cu, navps = f(e.get('cu_size_est')), f(e.get('nav_per_share_krw'))
        if not (cu and navps and fx) or e.get('cu_src') != 'KIS' or e.get('region') == '국내':
            continue
        base = navps / fx * cu
        for r in by.get(e['etf_code'], []):
            v = f(r.get('value_usd_per_cu'))
            r['weight_pct'] = round(v / base * 100, 3) if v else r.get('weight_pct')
        e['us_stock_weight_pct'] = round(sum(f(r['weight_pct']) or 0 for r in by.get(e['etf_code'], []) if r['instrument'] == 'STOCK'), 1)
    return 'KIS %d건 호출, CU %d/%d개 확인, 오류 %d' % (k.calls, used, len(E), len(k.errors))


# ---------- 계산 ----------
def positions(F, keep):
    pos = {}
    for r in F:
        if r['etf_code'] in keep and r['instrument'] in ('STOCK', 'ETF', 'KR_STOCK', 'KR_ETF') and r['ticker']:
            e = pos.setdefault(r['etf_code'], {})
            p = e.setdefault(r['ticker'], [0.0, 0.0, f(r['price_usd']) or 0.0])
            p[0] += f(r['cu_qty']) or 0
            p[1] += f(r['weight_pct']) or 0
    return pos


def compute_trades(D, prev, cur, E, fx):
    """prev, cur: {etf: {ticker: [qty, w, price]}}. 1좌당 수량 = CU당 수량 / CU 좌수."""
    emap = {e['etf_code']: e for e in E}
    out, cu_fix, ca = [], [], []
    for etf, now in cur.items():
        if etf not in prev['positions'] or etf not in emap:
            continue
        old, e = prev['positions'][etf], emap[etf]
        cu = f(e.get('cu_size_est'))
        navps = f(e.get('nav_per_share_krw')) or 1
        shares = f(e.get('shares')) or (f(e.get('total_nav_krw')) or 0) / navps
        if not cu:
            continue
        ratios = [now[t][0] / old[t][0] for t in now if t in old and old[t][0] > 0 and now[t][0] > 0]
        scale = statistics.median(ratios) if len(ratios) >= 5 else 1.0
        if abs(scale - 1) <= CU_JUMP:
            scale = 1.0
        else:
            cu_fix.append('%s x%.2f' % (etf, scale))
        for t in set(old) | set(now):
            p0, p1 = old.get(t), now.get(t)
            q0 = p0[0] * scale / cu if p0 else 0.0
            q1 = p1[0] / cu if p1 else 0.0
            w0, w1 = (p0[1] if p0 else 0.0), (p1[1] if p1 else 0.0)
            if max(w0, w1) < MIN_W:
                continue
            if not p0 or q0 == 0:
                act = 'NEW'
            elif not p1 or q1 == 0:
                act = 'EXIT'
            elif q1 > q0 * 1.005:
                act = 'ADD'
            elif q1 < q0 * 0.995:
                act = 'TRIM'
            else:
                continue
            if act in ('ADD', 'TRIM') and w0 > 0 and abs(q1 / q0 - 1) >= CA_QTY and abs(w1 / w0 - 1) < CA_W:
                act = 'CA?'
                ca.append('%s %s' % (etf, t))
            price = (p1 or p0)[2] or 0
            if act == 'CA?':
                est = 0
            elif price:
                est = (q1 - q0) * shares * price * fx
            else:   # 국내 종목: 가격이 없어 비중×순자산으로 어림
                aum = f(e.get('total_nav_krw')) or 0
                est = (w1 / 100 * aum if act == 'NEW' else -w0 / 100 * aum if act == 'EXIT' else (q1 / q0 - 1) * w0 / 100 * aum)
            out.append(dict(d=D, p=prev['date'], e=etf, t=t, a=act, q0=round(q0, 8), q1=round(q1, 8),
                            krw=round(est), w0=round(w0, 3), w1=round(w1, 3)))
    return out, cu_fix, ca


def tags():
    p = os.path.join(HERE, 'etf_tags.csv')
    return {r['etf_code']: r['idea_signal'] for r in rd(p)} if os.path.exists(p) else {}


def etf_rows(E):
    tg = tags()
    out = []
    for e in E:
        strat = e.get('strategy') or '주식'
        sig = tg.get(e['etf_code']) or ('보통' if strat == '주식' else '낮음')
        out.append(dict(code=e['etf_code'], name=e['etf_name'], brand=e['brand'], house=e['house'], strategy=strat,
                        region=e.get('region') or ('해외' if '미국' in e['etf_name'] else '국내'),
                        index=e.get('base_index'), aum=round((f(e.get('total_nav_krw')) or 0) / 1e8),
                        n=int(f(e.get('holdings_count')) or 0), fee=f(e.get('total_fee_pct')),
                        listed=e.get('listed_date'), signal=sig, cu=int(f(e.get('cu_size_est')) or 0), cu_src=e.get('cu_src', '추정'),
                        themes=e.get('themes') or [], rule=e.get('strategy_rule'),
                        asof=e.get('source_date'), src=e.get('holdings_src') or 'wisereport'))
    out.sort(key=lambda x: -x['aum'])
    return out


def hold_rows(etfs, cur):
    em = {x['code']: x for x in etfs}
    hold = []
    for etf, ps in cur.items():
        x = em.get(etf)
        if not x:
            continue
        for t, (q, w, pr) in ps.items():
            if w >= MIN_W:
                hold.append([etf, t, round(w, 2), round(x['aum'] * w / 100, 1)])
    return hold


THEMES = ['AI', '반도체', '바이오', '헬스케어', '배당', '로봇', '휴머노이드', '우주', '방산', '전력', '인프라', '테크', '성장', '가치',
          '소비', '플랫폼', '2차전지', '신재생', '나스닥', 'S&P500', '양자', '자율주행', '금융', '중소형', '빅테크', '소프트웨어']
ACT_BUY, ACT_SELL = ('NEW', 'ADD'), ('EXIT', 'CUT')


def days_list():
    return sorted(os.path.basename(x)[:10] for x in glob.glob(P('docs', 'days', '*.json')))


def save_day(pw, D, etfs, hold, names, perf):
    """그날 하루치 화면 재료(지난 날 다시 보기용). 매매·비중 추이는 최신 묶음에 있고 화면이 날짜로 자른다."""
    codes = {x['code'] for x in etfs}
    used = {t for _, t, _, _ in hold}
    snap = dict(asof=D, etfs=etfs, perf={c: perf[c] for c in codes if c in perf},
                bench={lab: perf.get(code) for lab, code in RT.BENCH.items()}, hold=hold,
                names={t: names.get(t, t) for t in used}, ai=AI.bundle_part(pw, D))
    os.makedirs(P('docs', 'days'), exist_ok=True)
    vault.save(P('docs', 'days', '%s.json' % D), snap, pw)


def house_view(D, etfs, hold, names, trades):
    """운용사별 뷰 한 줄씩(BigQuery house_view). '주식' 전략만, 운용사 비중 = 순자산 가중 평균."""
    em = {x['code']: x for x in etfs if x['strategy'] == '주식'}
    H = {}
    for x in em.values():
        h = H.setdefault(x['house'], dict(brand={}, etfs=[], aum=0, ww={}))
        h['brand'][x['brand']] = h['brand'].get(x['brand'], 0) + x['aum'] + 1
        h['etfs'].append(x); h['aum'] += x['aum']
    for etf, t, w, eok in hold:
        if etf in em:
            h = H[em[etf]['house']]
            h['ww'][t] = h['ww'].get(t, 0) + em[etf]['aum'] * w
    flows = {}
    for tr in trades:
        if tr['d'] != D or tr['e'] not in em or tr['a'] not in ACT_BUY + ACT_SELL:
            continue
        m = flows.setdefault(em[tr['e']]['house'], {})
        m[tr['t']] = m.get(tr['t'], 0) + (tr.get('krw') or 0)
    rows = []
    for house, h in H.items():
        w = {t: v / h['aum'] for t, v in h['ww'].items()} if h['aum'] else {}
        top = sorted(w.items(), key=lambda kv: -kv[1])[:10]
        cnt = {}
        for x in h['etfs']:
            for k in THEMES:
                if k in x['name']:
                    cnt[k] = cnt.get(k, 0) + x['aum'] + 1
        th = [k for k, _ in sorted(cnt.items(), key=lambda kv: -kv[1])[:3]]
        focus = (('·'.join(th) + ' 중심. ') if th else '') + ('가장 크게 든 종목은 ' + ', '.join('%s %.1f%%' % (names.get(t, t), v) for t, v in top[:3]) + '.' if top else '')
        fl = sorted((flows.get(house) or {}).items(), key=lambda kv: -kv[1])
        rows.append(dict(date=D, house=house, brand=max(h['brand'], key=h['brand'].get), n_etf=len(h['etfs']), aum_eok=float(h['aum']),
                         focus=focus,
                         top=json.dumps([[t, names.get(t, t), round(v, 2)] for t, v in top], ensure_ascii=False),
                         buys=json.dumps([[t, names.get(t, t), round(v / 1e8, 1)] for t, v in fl if v > 0][:10], ensure_ascii=False),
                         sells=json.dumps([[t, names.get(t, t), round(v / 1e8, 1)] for t, v in fl[::-1] if v < 0][:10], ensure_ascii=False),
                         etfs=json.dumps([[x['code'], x['name'], x['aum']] for x in sorted(h['etfs'], key=lambda x: -x['aum'])], ensure_ascii=False)))
    rows.sort(key=lambda r: -r['aum_eok'])
    return rows


def AI_load(pw, c, D):
    return bq.load_ai(c, D, AI.bq_rows(pw, D), AI.notes(pw)['class'])


def build_bundle(D, etfs, hold, names, trades, series, note, kis_note, perf):
    cut = (datetime.date.fromisoformat(D) - datetime.timedelta(days=KEEP_TRADE_DAYS)).isoformat()
    codes = {x['code'] for x in etfs}
    recent = [tr for tr in trades if tr['d'] >= cut and tr['e'] in codes]
    used = {t for _, t, _, _ in hold} | {tr['t'] for tr in recent}
    sdates = series['dates'][-120:]
    srows = {}
    for key, vals in series['rows'].items():
        v = vals[-len(sdates):] if sdates else []
        if any(x is not None and x >= 0.3 for x in v):
            srows[key] = v
    bench = {lab: perf.get(code) for lab, code in RT.BENCH.items()}
    return dict(meta=dict(asof=D, made=datetime.datetime.now(KST).strftime('%Y-%m-%d %H:%M'), note=note, kis=kis_note,
                          first=series['dates'][0] if series['dates'] else D, n_trades_all=len(trades), min_w=MIN_W,
                          bench_codes=RT.BENCH, days=sorted(set(days_list()) | {D})),
                etfs=etfs, perf={c: perf[c] for c in codes if c in perf}, bench=bench,
                hold=hold, names={t: names.get(t, t) for t in used}, trades=recent, series=dict(dates=sdates, rows=srows))


def build_brief(D, etfs, hold, names, trades, perf):
    """협의체(총평)가 읽을 하루치 재료 — 숫자만, 해석은 협의체가 한다."""
    em = {x['code']: x for x in etfs}
    nm = lambda t: names.get(t, t)
    bench = {lab: perf.get(code) for lab, code in RT.BENCH.items()}
    def r(code, p):
        return (perf.get(code) or {}).get(p)
    def beat(x, p):
        b = bench.get('QQQ') or {}
        return None if r(x['code'], p) is None or b.get(p) is None else r(x['code'], p) > b[p]
    etf_list = [dict(code=x['code'], name=x['name'], house=x['house'], region=x['region'], strategy=x['strategy'], aum_eok=x['aum'],
                     ret={p: r(x['code'], p) for p in ('1D', '1W', '1M', '3M', 'YTD', '1Y')},
                     beat_bench_3m=beat(x, '3M'), beat_bench_1y=beat(x, '1Y')) for x in etfs]
    # 운용사별 합산 비중(주식 전략, 순자산 가중) 상위
    houses = {}
    for etf, t, w, eok in hold:
        x = em.get(etf)
        if not x or x['strategy'] != '주식':
            continue
        h = houses.setdefault((x['house'], x['region']), dict(nav=0, ww={}, etfs=set()))
        h['etfs'].add(etf)
        h['ww'][t] = h['ww'].get(t, 0) + x['aum'] * w
    hs = []
    for (house, region), h in houses.items():
        nav = sum(em[c]['aum'] for c in h['etfs'])
        top = sorted(h['ww'].items(), key=lambda kv: -kv[1])[:12]
        hs.append(dict(house=house, region=region, n_etf=len(h['etfs']), aum_eok=nav,
                       top=[[nm(t), round(v / nav, 2) if nav else None] for t, v in top]))
    hs.sort(key=lambda x: -x['aum_eok'])
    # 합의: 여러 운용사가 함께 든 종목
    cons = {}
    for etf, t, w, eok in hold:
        x = em.get(etf)
        if not x or x['strategy'] != '주식':
            continue
        c = cons.setdefault((x['region'], t), dict(houses=set(), etfs=0, eok=0.0))
        c['houses'].add(x['house'])
        c['etfs'] += 1
        c['eok'] += eok
    consensus = sorted([dict(region=k[0], name=nm(k[1]), n_house=len(v['houses']), n_etf=v['etfs'], eok=round(v['eok']))
                        for k, v in cons.items()], key=lambda z: (-z['n_house'], -z['eok']))[:60]
    # 매매: 최근 기준일과 최근 5개 기준일 묶음
    tdates = sorted({t['d'] for t in trades})
    last = tdates[-1] if tdates else None
    last5 = set(tdates[-5:])
    def agg(ts):
        g = {}
        for t in ts:
            x = em.get(t['e'])
            if not x or t['a'] not in ('NEW', 'ADD', 'TRIM', 'EXIT'):
                continue
            a = g.setdefault((x['region'], t['t']), dict(buy=set(), sell=set(), net=0.0, new=0, exit=0))
            (a['buy'] if t['a'] in ('NEW', 'ADD') else a['sell']).add(x['house'])
            a['net'] += t['krw'] / 1e8
            a['new'] += t['a'] == 'NEW'
            a['exit'] += t['a'] == 'EXIT'
        return sorted([dict(region=k[0], name=nm(k[1]), buy_houses=sorted(v['buy']), sell_houses=sorted(v['sell']),
                            net_eok=round(v['net'], 1), new=v['new'], exit=v['exit']) for k, v in g.items()],
                      key=lambda z: -abs(z['net_eok']))[:50]
    return dict(asof=D, trade_last_date=last, trade_dates=tdates[-10:], bench=bench, etfs=etf_list, houses=hs,
                consensus=consensus, trades_last_day=agg([t for t in trades if t['d'] == last]),
                trades_last5=agg([t for t in trades if t['d'] in last5]),
                note='미국 상황 추적용: 미국 주식과 연관된 국내 상장 주식형 액티브 ETF만. 보유 기록이 쌓인 날이 짧으면 변화 해석은 조심스럽게. 수익률은 수정종가(분배 반영) 원화 누적 수익률, 벤치마크는 국내 상장 추종 ETF(QQQ=TIGER 미국나스닥100, SPY=TIGER 미국S&P500).')


def bq_rows(D, etfs, hold, names, trades, perf):
    master = [dict(asof=D, etf_code=x['code'], etf_name=x['name'], brand=x['brand'], house=x['house'], region=x['region'],
                   strategy=x['strategy'], aum_eok=x['aum'], listed=x['listed'], fee_pct=x['fee'], n_holdings=x['n']) for x in etfs]
    hold_r = [dict(date=D, etf_code=e, key=t, name=names.get(t, t), weight_pct=w, eok=eok) for e, t, w, eok in hold]
    tr = [dict(date=t['d'], prev_date=t['p'], etf_code=t['e'], key=t['t'], name=names.get(t['t'], t['t']), action=t['a'],
               q0=t['q0'], q1=t['q1'], w0=t['w0'], w1=t['w1'], krw=t['krw']) for t in trades]
    lab = {v: k for k, v in RT.BENCH.items()}
    ret = []
    for c, v in perf.items():
        if not v.get('asof'):
            continue
        ret.append(dict(asof=bq.iso(v['asof']), code=c, label=lab.get(c), total_return=bool(v.get('tr')),
                        **{'r_' + p.lower(): v.get(p) for p in RT.PERIODS}))
    return master, hold_r, tr, ret


def update_series(series, D, cur, E):
    em = {e['etf_code']: e for e in E}
    hnav, ww = {}, {}
    for etf, ps in cur.items():
        if etf not in em:
            continue
        h, nav = em[etf]['house'], f(em[etf]['total_nav_krw']) or 0
        hnav[h] = hnav.get(h, 0) + nav
        for t, (q, w, pr) in ps.items():
            ww[(h, t)] = ww.get((h, t), 0) + nav * w
    if D in series['dates']:
        i = series['dates'].index(D)
    else:
        series['dates'].append(D)
        for v in series['rows'].values():
            v.append(None)
        i = len(series['dates']) - 1
    n = len(series['dates'])
    for (h, t), x in ww.items():
        key = h + '|' + t
        v = series['rows'].setdefault(key, [None] * n)
        v[i] = round(x / hnav[h], 2) if hnav.get(h) else None
    if n > KEEP_SERIES:
        k = n - KEEP_SERIES
        series['dates'] = series['dates'][k:]
        series['rows'] = {key: v[k:] for key, v in series['rows'].items() if any(x is not None for x in v[k:])}
    return series


def with_site_trades(pw, E, names, trades):
    """운용사 사이트 과거 보유가 있으면 그걸로 만든 매매를 합친다(이름도 보탬)."""
    H = hist_merge.load_all(ROOT, pw)
    if not H:
        return trades
    emeta = {e['etf_code']: dict(cu=f(e.get('cu_size_est')) or 0, shares=f(e.get('shares')) or 0) for e in E}
    H = {c: h for c, h in H.items() if c in emeta}   # 지금 대상 ETF만
    site, add = hist_merge.trades(H, emeta, names)
    for k, v in add.items():
        names.setdefault(k, v)
    out = hist_merge.merge(trades, site)
    print('사이트 과거 보유 ETF %d개 → 매매 %d건 합침' % (len(H), len(site)))
    return out


def update_returns(k, pw, codes, today):
    store = vault.load(P('data', 'prices.json'), pw, {})
    note = ''
    if k:
        c1 = RT.update_prices(k, sorted(set(codes) | set(RT.BENCH.values()) | {RT.CAL_CODE}), store, today)
        note = '시세 %d건 조회(수정종가)' % c1
        vault.save(P('data', 'prices.json'), store, pw)
    return RT.compute(store, codes), note


def ai_catchup(pw, state, force=False):
    """AI 설정이 있으면 분류 안 된 ETF를 분류하고(그날 원자료로) 상태에 반영한다."""
    if not AI.config(pw):
        return False
    D = state['date']
    day = vault.load(P('data', 'daily', '%s.json' % D), pw, None) or {}
    names = dict(state['names'])
    for r in day.get('security') or []:
        names.setdefault(r['ticker'], r['name_kr'] or r['name_en'])
    n = AI.classify(pw, state['etfs'], day.get('pdf') or [], names, force=force)
    ch = AI.apply_class(pw, state['etfs'])
    if n or ch:
        vault.save(P('data', 'state.json'), state, pw)
    return bool(n or ch)


def publish(pw, perf=None, kis_note='', ai_force=False):
    """저장된 상태로 사이트 묶음만 다시 만든다(수익률만 바뀐 날)."""
    state = vault.load(P('data', 'state.json'), pw)
    if not state:
        return
    D = state['date']
    ai_catchup(pw, state)
    trades = with_site_trades(pw, state['etfs'], state['names'], vault.load(P('data', 'trades.json'), pw, []))
    series = vault.load(P('data', 'series.json'), pw, {'dates': [], 'rows': {}})
    etfs = etf_rows(state['etfs'])
    EQ = {x['code'] for x in etfs if x['strategy'] == '주식'}
    cur = {e: p for e, p in state['positions'].items() if e in EQ}
    hold = hold_rows(etfs, cur)
    if perf is None:
        store = vault.load(P('data', 'prices.json'), pw, {})
        perf = RT.compute(store, [x['code'] for x in etfs])
    hv = house_view(D, etfs, hold, state['names'], trades)
    if AI.summarize(pw, D, hv, force=ai_force):
        c = bq.client()
        if c:
            print('BigQuery AI', AI_load(pw, c, D))
    store = vault.load(P('data', 'prices.json'), pw, {})
    save_day(pw, D, etfs, hold, state['names'], RT.compute(store, [x['code'] for x in etfs], D.replace('-', '')))
    old = vault.load(P('docs', 'data.json'), pw, {}) or {}
    bundle = build_bundle(D, etfs, hold, state['names'], trades, series, (old.get('meta') or {}).get('note', ''),
                          kis_note or (old.get('meta') or {}).get('kis', ''), perf)
    bundle['ai'] = AI.bundle_part(pw, D)
    vault.save(P('docs', 'data.json'), bundle, pw)
    print('사이트 묶음', D, 'ETF', len(etfs), '날짜', len(bundle['meta']['days']))


def snapshots(pw):
    """지난 수집일(data/daily)마다 하루치 조각과 운용사별 뷰를 다시 만든다. 대상은 지금 대상 ETF(미국 관련)만."""
    state = vault.load(P('data', 'state.json'), pw)
    if not state:
        return
    keep = {e['etf_code'] for e in state['etfs']}
    names = dict(state['names'])
    store = vault.load(P('data', 'prices.json'), pw, {})
    trades = with_site_trades(pw, state['etfs'], names, vault.load(P('data', 'trades.json'), pw, []))
    c = bq.client()
    for fp in sorted(glob.glob(P('data', 'daily', '*.json'))):
        day = vault.load(fp, pw)
        if not day:
            continue
        D = day['date']
        E = [e for e in day['etf'] if e['etf_code'] in keep]
        AI.apply_class(pw, E)
        for r in day.get('security') or []:
            names.setdefault(r['ticker'], r['name_kr'] or r['name_en'])
        etfs = etf_rows(E)
        EQ = {x['code'] for x in etfs if x['strategy'] == '주식'}
        hold = hold_rows(etfs, positions(day['pdf'], EQ))
        save_day(pw, D, etfs, hold, names, RT.compute(store, [x['code'] for x in etfs], D.replace('-', '')))
        n = bq.load_house_view(c, D, house_view(D, etfs, hold, names, trades)) if c else 0
        print('하루 조각', D, 'ETF', len(etfs), '보유', len(hold), '운용사 뷰', n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--publish', action='store_true', help='수집 없이 수익률만 반영')
    ap.add_argument('--snapshots', action='store_true', help='지난 수집일 하루치 조각·운용사 뷰 다시 만들기')
    ap.add_argument('--ai', action='store_true', help='AI 설정이 바뀐 뒤: 분류 안 된 ETF 분류·오늘 운용사 요약 다시 쓰기')
    ap.add_argument('--sleep', type=float, default=0.45)
    a = ap.parse_args()
    pw = os.environ.get('SITE_PASSWORD') or ''
    if not pw:
        sys.exit('SITE_PASSWORD 시크릿이 없어요.')
    today = datetime.datetime.now(KST).strftime('%Y%m%d')
    if a.snapshots:
        snapshots(pw)
        publish(pw)
        output(updated='true', date='snapshots')
        return
    if a.ai:
        publish(pw, ai_force=True)
        output(updated='true', date='ai')
        return
    if a.publish:
        publish(pw)
        output(updated='true', date='publish')
        return
    state = vault.load(P('data', 'state.json'), pw)
    pdate = state['date'] if state else None
    T = target_day()
    probe = [wise_date(c) for c in PROBE]
    import registry as REG
    kr_codes = [c for h in ('TIGER', 'KoAct', 'RISE', 'KIWOOM') for c in REG.codes_of(h)]
    site_new = bool(pdate) and T > pdate and (site_has(T) or kr_has(pw, T, kr_codes))
    # 하루 늦게 채운 ETF가 그사이 그날 자료를 얻었으면(한국 서버 우편함·WiseReport) 그날을 다시 만든다
    stale = [e['etf_code'] for e in (state or {}).get('etfs', []) if (e.get('source_date') or pdate) < (pdate or '')]
    refresh = bool(stale) and not site_new and (kr_has(pw, pdate, [c for c in stale if c in kr_codes]) or wise_date(stale[0]) == pdate)
    print('직전 기준일', pdate, '/ 받을 날', T, '/ 홈페이지', 'O' if site_new else '-', '/ WiseReport', probe,
          '/ 하루 늦은 ETF', len(stale), '→ 다시' if refresh else '')
    k, kmsg = kis_open()
    if pdate and not a.force and not site_new and not refresh and all(d in (None, pdate) for d in probe):
        # 새 보유 자료는 없지만 수익률(가격)은 매일 바뀐다
        etfs = etf_rows(state['etfs'])
        perf, rnote = update_returns(k, pw, [x['code'] for x in etfs], today)
        print('NO_UPDATE 보유 / 수익률만 갱신:', rnote or kmsg)
        publish(pw, perf, rnote or kmsg)
        c = bq.client()
        if c:
            EQ = {x['code'] for x in etfs if x['strategy'] == '주식'}
            hold = hold_rows(etfs, {e: p for e, p in state['positions'].items() if e in EQ})
            trades = with_site_trades(pw, state['etfs'], state['names'], vault.load(P('data', 'trades.json'), pw, []))
            brief = build_brief(pdate, etfs, hold, state['names'], trades, perf)
            n = bq.load_all(c, pdate, *bq_rows(pdate, etfs, hold, state['names'], trades, perf), brief,
                            house_view(pdate, etfs, hold, state['names'], trades))
            print('BigQuery 적재', n)
        output(updated='true', date=pdate)
        return
    tmp = tempfile.mkdtemp()
    # 보통 6~8분(홈페이지 PDF 포함). 11/27 07:57 실행은 이 단계에서 응답 없이 78분 멈춰 한도로 취소됐다 → 25분 넘으면 끊고 한 번만 다시
    for attempt in (1, 2):
        try:
            subprocess.run([sys.executable, '-I', os.path.join(HERE, 'collect_active_etf.py'), '--out', tmp, '--sleep', str(a.sleep),
                            '--date', pdate if refresh else T], check=True, timeout=1500)
            break
        except subprocess.TimeoutExpired:
            print('보유 수집 25분 넘어 끊음(%d번째)' % attempt)
            if attempt == 2:
                raise
            for fn_ in glob.glob(os.path.join(tmp, '*')):
                os.remove(fn_)
    D = sorted(glob.glob(os.path.join(tmp, 'dim_etf_*.csv')))[-1][-14:-4]
    if pdate and D < pdate:
        print('NO_UPDATE (더 옛날 자료)')
        output(updated='false')
        return
    E = rd(os.path.join(tmp, 'dim_etf_%s.csv' % D))
    F = rd(os.path.join(tmp, 'fact_pdf_daily_%s.csv' % D))
    S = rd(os.path.join(tmp, 'dim_security_%s.csv' % D))
    U = rd(os.path.join(tmp, 'unmatched_names_%s.csv' % D)) if os.path.exists(os.path.join(tmp, 'unmatched_names_%s.csv' % D)) else []
    kis_note = kis_enrich(k, E, F) if k else kmsg
    print(kis_note)
    fx = f(E[0]['fx_usdkrw']) or 0
    if AI.config(pw):   # 새로 나온 ETF 분류(AI) → 전략 바꾸기. 예전에 분류한 것은 저장된 결과를 쓴다
        AI.classify(pw, E, F, {r['ticker']: (r['name_kr'] or r['name_en']) for r in S})
        print('AI 분류로 전략 바뀐 ETF', AI.apply_class(pw, E))
    EQ = {e['etf_code'] for e in E if e['strategy'] == '주식'}
    cur = positions(F, EQ)
    fp = os.path.join(tmp, 'failed_codes.txt')
    failed = [c for c in (open(fp).read().split() if os.path.exists(fp) else []) if c]
    if state:   # 그날 못 받은 ETF는 직전 보유를 그대로 이어 쓴다(매매 없음)
        for c in failed:
            if c in state['positions'] and c not in cur:
                cur[c] = state['positions'][c]
        prev_e = {e['etf_code']: e for e in (state.get('etfs') or [])}
        for c in failed:
            if c in prev_e and c not in {e['etf_code'] for e in E}:
                E.append(prev_e[c])
    if len(failed) > len(E) // 3:
        sys.exit('못 받은 ETF가 너무 많아요(%d개). 다음 회차에 다시 해요.' % len(failed))
    names = (state or {}).get('names', {})
    names.update({r['ticker']: (r['name_kr'] or r['name_en']) for r in S})
    trades = vault.load(P('data', 'trades.json'), pw, [])
    trades = [t for t in trades if t['d'] != D]
    note = '첫 수집' if not state else ''
    new = []
    base = state if (state and D != pdate) else (prev_snapshot(pw, D) if state else None)   # 같은 날 다시 만들 때는 그 전 수집일과 비교
    if base:
        new, cu_fix, ca = compute_trades(D, base, cur, E, fx)
        trades += new
        note = '직전 %s 대비 매매 %d건, CU 보정 %d, 분할 의심 %d' % (base['date'], len(new), len(cu_fix), len(ca))
    print('매매 추정', len(new), '건 / 누적', len(trades))
    series = vault.load(P('data', 'series.json'), pw, {'dates': [], 'rows': {}})
    series = update_series(series, D, cur, E)
    etfs = etf_rows(E)
    perf, rnote = update_returns(k, pw, [x['code'] for x in etfs], today)
    print('수익률:', rnote)
    vault.save(P('data', 'daily', '%s.json' % D), dict(date=D, etf=E, pdf=F, security=S, unmatched=U), pw)
    vault.save(P('data', 'state.json'), dict(date=D, positions=cur, names=names, etfs=E), pw)
    vault.save(P('data', 'trades.json'), trades, pw)
    vault.save(P('data', 'series.json'), series, pw)
    hold = hold_rows(etfs, cur)
    trades = with_site_trades(pw, E, names, trades)
    c = bq.client()
    hv = house_view(D, etfs, hold, names, trades)
    AI.summarize(pw, D, hv)
    store = vault.load(P('data', 'prices.json'), pw, {})
    save_day(pw, D, etfs, hold, names, RT.compute(store, [x['code'] for x in etfs], D.replace('-', '')))
    bundle = build_bundle(D, etfs, hold, names, trades, series, note, kis_note, perf)
    bundle['ai'] = AI.bundle_part(pw, D)
    vault.save(P('docs', 'data.json'), bundle, pw)
    if c:
        brief = build_brief(D, etfs, hold, names, trades, perf)
        n = bq.load_all(c, D, *bq_rows(D, etfs, hold, names, trades, perf), brief, hv)
        print('BigQuery 적재', n)
        if AI.config(pw):
            print('BigQuery AI', AI_load(pw, c, D))
    print('기준일', D, 'ETF', len(E), '보유행', len(F), '웹앱 보유', len(bundle['hold']), '못 받은 ETF', len(failed))
    output(updated='true', date=D)


if __name__ == '__main__':
    main()
