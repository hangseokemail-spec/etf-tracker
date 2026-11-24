"""매일 수집 — 깃허브 액션에서 돈다.

1) WiseReport 기준일 확인 → 새 PDF가 없으면 끝 (--force 로 강제)
2) collect_us_active_etf.py 로 70여 개 ETF 구성종목 수집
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
import datetime
import glob
import os
import re
import statistics
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402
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
    req = urllib.request.Request('https://navercomp.wisereport.co.kr/v2/ETF/index.aspx?cmp_cd=' + code, headers={'User-Agent': 'Mozilla/5.0'})
    html = urllib.request.urlopen(req, timeout=30).read().decode('utf-8', 'ignore')
    m = re.search(r'"TRD_DT":"(\d{4}-\d{2}-\d{2})"', html)
    return m.group(1) if m else None


def output(**kw):
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as fh:
            for k, v in kw.items():
                fh.write('%s=%s\n' % (k, v))


# ---------- 한투 API 보강 ----------
def kis_enrich(E, F):
    k = KIS()
    if not k.ok:
        return 'KIS 키 없음 — 추정값 사용'
    try:
        k.auth()
    except Exception as e:
        return 'KIS 인증 실패(%s) — 추정값 사용' % type(e).__name__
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
        if not (cu and navps and fx) or e.get('cu_src') != 'KIS':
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
        if r['etf_code'] in keep and r['instrument'] in ('STOCK', 'ETF') and r['ticker']:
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
            est = 0 if act == 'CA?' else (q1 - q0) * shares * price * fx
            out.append(dict(d=D, p=prev['date'], e=etf, t=t, a=act, q0=round(q0, 8), q1=round(q1, 8),
                            krw=round(est), w0=round(w0, 3), w1=round(w1, 3)))
    return out, cu_fix, ca


def tags():
    p = os.path.join(HERE, 'etf_tags.csv')
    return {r['etf_code']: r['idea_signal'] for r in rd(p)} if os.path.exists(p) else {}


def build_bundle(D, E, cur, names, trades, series, note, kis_note):
    tg = tags()
    etfs = []
    for e in E:
        sig = tg.get(e['etf_code']) or ('보통' if e['strategy'] == '주식' else '낮음')
        etfs.append(dict(code=e['etf_code'], name=e['etf_name'], brand=e['brand'], house=e['house'], strategy=e['strategy'],
                         scope=e['scope'], index=e['base_index'], aum=round((f(e['total_nav_krw']) or 0) / 1e8),
                         us_w=f(e['us_stock_weight_pct']), n=int(f(e['holdings_count']) or 0), fee=f(e['total_fee_pct']),
                         listed=e['listed_date'], signal=sig, cu=int(f(e['cu_size_est']) or 0), cu_src=e.get('cu_src', '추정')))
    etfs.sort(key=lambda x: -x['aum'])
    em = {x['code']: x for x in etfs}
    # 보유: 주식형 ETF, 비중 0.05% 이상
    hold = []
    for etf, ps in cur.items():
        x = em.get(etf)
        if not x:
            continue
        for t, (q, w, pr) in ps.items():
            if w >= MIN_W:
                hold.append([etf, t, round(w, 2), round(x['aum'] * w / 100, 1)])
    # 종목별 합의
    cons = {}
    for etf, t, w, eok in hold:
        c = cons.setdefault(t, dict(t=t, houses=set(), etfs=0, eok=0.0, maxw=0.0))
        c['houses'].add(em[etf]['house'])
        c['etfs'] += 1
        c['eok'] += eok
        c['maxw'] = max(c['maxw'], w)
    consensus = sorted([dict(t=c['t'], nh=len(c['houses']), ne=c['etfs'], eok=round(c['eok']), maxw=round(c['maxw'], 2),
                             houses=sorted(c['houses'])) for c in cons.values()], key=lambda r: (-r['nh'], -r['eok'], r['t']))
    # 운용사별 합산 비중 (주식형 ETF 순자산 가중)
    hnav = {}
    for etf in cur:
        if etf in em:
            hnav[em[etf]['house']] = hnav.get(em[etf]['house'], 0) + em[etf]['aum']
    hs = {}
    for etf, t, w, eok in hold:
        h = em[etf]['house']
        r = hs.setdefault((h, t), dict(h=h, t=t, ww=0.0, eok=0.0, ne=0))
        r['ww'] += em[etf]['aum'] * w
        r['eok'] += eok
        r['ne'] += 1
    nh = {c['t']: c['nh'] for c in consensus}
    house_stock = sorted([dict(h=r['h'], t=r['t'], w=round(r['ww'] / hnav[r['h']], 2) if hnav.get(r['h']) else 0,
                               eok=round(r['eok'], 1), ne=r['ne'], nh=nh.get(r['t'], 0)) for r in hs.values()],
                         key=lambda r: (r['h'], -r['w']))
    # 주간 합의 (최근 8주)
    weeks = {}
    for tr in trades:
        if tr['a'] not in ('NEW', 'ADD', 'EXIT', 'TRIM') or tr['e'] not in em:
            continue
        d = datetime.date.fromisoformat(tr['d'])
        wk = (d - datetime.timedelta(days=d.weekday())).isoformat()
        r = weeks.setdefault((wk, tr['t']), dict(wk=wk, t=tr['t'], buy=set(), sell=set(), net=0.0))
        (r['buy'] if tr['a'] in ('NEW', 'ADD') else r['sell']).add(em[tr['e']]['house'])
        r['net'] += tr['krw'] / 1e8
    wk_rows = sorted([dict(wk=r['wk'], t=r['t'], buy=sorted(r['buy']), sell=sorted(r['sell']), net=round(r['net'], 1))
                      for r in weeks.values() if len(r['buy']) + len(r['sell']) >= 2],
                     key=lambda r: (r['wk'], len(r['buy']) + len(r['sell']), abs(r['net'])), reverse=True)[:400]
    cut = (datetime.date.fromisoformat(D) - datetime.timedelta(days=KEEP_TRADE_DAYS)).isoformat()
    recent = [tr for tr in trades if tr['d'] >= cut]
    used = {t for _, t, _, _ in hold} | {tr['t'] for tr in recent}
    sdates = series['dates'][-120:]
    srows = {}
    for key, vals in series['rows'].items():
        v = vals[-len(sdates):] if sdates else []
        if any(x is not None and x >= 0.3 for x in v):
            srows[key] = v
    return dict(meta=dict(asof=D, made=datetime.datetime.now(KST).strftime('%Y-%m-%d %H:%M'), note=note, kis=kis_note,
                          first=series['dates'][0] if series['dates'] else D, n_trades_all=len(trades), min_w=MIN_W),
                etfs=etfs, hold=hold, names={t: names.get(t, t) for t in used}, consensus=consensus,
                house_stock=house_stock, trades=recent, weekly=wk_rows, series=dict(dates=sdates, rows=srows))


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--sleep', type=float, default=0.45)
    a = ap.parse_args()
    pw = os.environ.get('SITE_PASSWORD') or ''
    if not pw:
        sys.exit('SITE_PASSWORD 시크릿이 없어요.')
    state = vault.load(P('data', 'state.json'), pw)
    pdate = state['date'] if state else None
    probe = [wise_date(c) for c in PROBE]
    print('직전 기준일', pdate, '/ WiseReport', probe)
    if pdate and not a.force and all(d in (None, pdate) for d in probe):
        print('NO_UPDATE')
        output(updated='false')
        return
    tmp = tempfile.mkdtemp()
    subprocess.run([sys.executable, '-I', os.path.join(HERE, 'collect_us_active_etf.py'), '--out', tmp, '--sleep', str(a.sleep)], check=True)
    D = sorted(glob.glob(os.path.join(tmp, 'dim_etf_*.csv')))[-1][-14:-4]
    if pdate and D < pdate:
        print('NO_UPDATE (더 옛날 자료)')
        output(updated='false')
        return
    E = rd(os.path.join(tmp, 'dim_etf_%s.csv' % D))
    F = rd(os.path.join(tmp, 'fact_pdf_daily_%s.csv' % D))
    S = rd(os.path.join(tmp, 'dim_security_%s.csv' % D))
    U = rd(os.path.join(tmp, 'unmatched_names_%s.csv' % D)) if os.path.exists(os.path.join(tmp, 'unmatched_names_%s.csv' % D)) else []
    kis_note = kis_enrich(E, F)
    print(kis_note)
    fx = f(E[0]['fx_usdkrw']) or 0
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
    if state and D != pdate:
        new, cu_fix, ca = compute_trades(D, state, cur, E, fx)
        trades += new
        note = '직전 %s 대비 매매 %d건, CU 보정 %d, 분할 의심 %d' % (pdate, len(new), len(cu_fix), len(ca))
    print('매매 추정', len(new), '건 / 누적', len(trades))
    series = vault.load(P('data', 'series.json'), pw, {'dates': [], 'rows': {}})
    series = update_series(series, D, cur, E)
    vault.save(P('data', 'daily', '%s.json' % D), dict(date=D, etf=E, pdf=F, security=S, unmatched=U), pw)
    vault.save(P('data', 'state.json'), dict(date=D, positions=cur, names=names, etfs=E), pw)
    vault.save(P('data', 'trades.json'), trades, pw)
    vault.save(P('data', 'series.json'), series, pw)
    bundle = build_bundle(D, E, cur, names, trades, series, note, kis_note)
    vault.save(P('docs', 'data.json'), bundle, pw)
    print('기준일', D, 'ETF', len(E), '보유행', len(F), '웹앱 보유', len(bundle['hold']), '못 받은 ETF', len(failed))
    output(updated='true', date=D)


if __name__ == '__main__':
    main()
