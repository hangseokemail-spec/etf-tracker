"""국내 액티브 ETF의 '미국 주식' 보유 변화 — 하루 한 장 (주문 O-etf-2, 2026-11-29 선생님 지시).

트래커 화면은 폐간(11/28)이지만, 일간지 총평에 쓸 재료만 코드로 만든다(Claude 토큰 없음, 비밀값 없음).
  1) collect_active_etf.py 그대로 수집(네이버 목록·WiseReport·운용사 PDF TIME/ACE/KODEX, 한투 '공개' 종목 마스터)
  2) 전략 '주식' ETF의 미국 주식(STOCK) 보유만 ETF마다 직전 보유일과 비교
  3) 비공개 원장 seoks-ledger에 쓴다
       snap/etf/us_hold/state.json          ETF마다 직전(prev)·지금(cur) 보유 — 다음 비교용
       snap/etf/us_changes/<발행일>.json    일간지가 04:40에 읽는 한 장
사용: python3 pipeline/us_changes.py --ledger <seoks-ledger 폴더> [--date YYYY-MM-DD] [--if-missing] [--csv 폴더]
  --date   운용사 홈페이지 보유 날짜(없으면 KST 16시 뒤면 오늘, 아니면 직전 평일)
  --csv    이미 받은 수집 결과 폴더(시험용 — 수집을 건너뜀)
발행일: KST 12시 전에 돌면 오늘, 뒤면 다음 날(저녁에 돌아 다음 아침 호가 읽음).
공개 저장소에는 결과를 두지 않는다(ETF·운용사·종목 이름은 비공개 원장에만).
"""
import argparse, csv, glob, json, os, statistics, sys, tempfile, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
KST = dt.timezone(dt.timedelta(hours=9))
MIN_W = 0.05      # 보유로 치는 비중(%) — 트래커와 같음
WSTEP = 1.0       # 비중 변화 기준(%p) — 주문서
QSTEP = 0.005     # 1CU당 수량 변화 ±0.5% — 트래커 매일 수집 기준과 같음


def holdings_day(now):
    d = now.date()
    if now.hour < 16:
        d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def edition_day(now):
    d = now.date() + (dt.timedelta(days=1) if now.hour >= 12 else dt.timedelta(0))
    return d.isoformat()


def collect(out, day):
    import collect_active_etf as C
    orig = C.site_grid

    def site_only(code, d):
        # 러너가 못 닿는 집의 '한국 서버 우편함' 자료는 잠겨 있어(비밀번호) 쓰지 않는다 → WiseReport로 채움
        import registry as REG
        house, _ = REG.source_of(code)
        if house not in C.SITE_HOUSES:
            return []
        return orig(code, d)
    C.site_grid = site_only
    argv = sys.argv
    sys.argv = ['collect_active_etf.py', '--out', out, '--date', day]
    try:
        C.main()
    finally:
        sys.argv = argv


def latest(folder, prefix):
    fs = sorted(glob.glob(os.path.join(folder, prefix + '_*.csv')))
    return list(csv.DictReader(open(fs[-1], encoding='utf-8'))) if fs else []


def fnum(x):
    try:
        return float(x) if x not in (None, '') else None
    except ValueError:
        return None


def snapshot(folder):
    etfs = {r['etf_code']: r for r in latest(folder, 'dim_etf')}
    snap = {}
    for r in latest(folder, 'fact_pdf_daily'):
        e = etfs.get(r['etf_code'])
        if not e or e.get('strategy') != '주식' or r.get('instrument') != 'STOCK' or not r.get('ticker'):
            continue
        q, w = fnum(r.get('cu_qty')) or 0.0, fnum(r.get('weight_pct'))
        if w is not None and w < MIN_W:
            continue
        if not q and not w:
            continue
        s = snap.setdefault(r['etf_code'], dict(date=r.get('source_date') or e.get('source_date'), name=e['etf_name'],
                                                house=e.get('house') or e.get('brand'), src=e.get('holdings_src'), h={}))
        nm = r.get('security_name_kr') or r.get('security_name_en') or r['raw_name']
        old = s['h'].get(r['ticker'])
        if old:   # 같은 티커가 두 줄(종류주 등)이면 더한다
            old[0] += q
            old[1] = None if (old[1] is None or w is None) else round(old[1] + w, 3)
        else:
            s['h'][r['ticker']] = [q, None if w is None else round(w, 3), nm]
    return snap


def update_state(state, snap):
    for code, s in snap.items():
        e = state.get(code) or {}
        cur = e.get('cur')
        if cur and s['date'] and cur.get('date') and s['date'] > cur['date']:
            e['prev'] = cur
        elif cur and s['date'] and cur.get('date') and s['date'] < cur['date']:
            continue   # 더 옛날 자료가 들어오면 무시
        e['cur'] = s
        state[code] = e
    return state


def compare(state):
    new, out, up, down, asof, prev_asof = [], [], [], [], [], []
    votes = defaultdict(lambda: defaultdict(int))   # ticker → house → +산 ETF수 −판 ETF수
    names = {}
    n = 0
    for code, e in sorted(state.items()):
        cur, prev = e.get('cur'), e.get('prev')
        if not cur or not prev or not (cur.get('date') and prev.get('date')) or cur['date'] <= prev['date']:
            continue
        n += 1
        asof.append(cur['date']); prev_asof.append(prev['date'])
        H, P, house, etf = cur['h'], prev['h'], cur['house'], cur['name']
        common = [t for t in H if t in P and H[t][0] and P[t][0]]
        k = statistics.median(H[t][0] / P[t][0] for t in common) if common else 1.0
        if abs(k - 1) <= 0.15:   # CU 좌수가 바뀐 날만 수량 보정(트래커 8절)
            k = 1.0
        for t, (q, w, nm) in H.items():
            names[t] = nm
            if t not in P:
                new.append(dict(ticker=t, name=nm, etf=etf, house=house, weight=w))
                votes[t][house] += 1
                continue
            pq, pw = P[t][0] * k, P[t][1]
            if w is not None and pw is not None:
                if w - pw >= WSTEP:
                    up.append(dict(ticker=t, name=nm, etf=etf, house=house, w_prev=pw, w_now=w))
                elif w - pw <= -WSTEP:
                    down.append(dict(ticker=t, name=nm, etf=etf, house=house, w_prev=pw, w_now=w))
            if pq and q:
                if q / pq > 1 + QSTEP:
                    votes[t][house] += 1
                elif q / pq < 1 - QSTEP:
                    votes[t][house] -= 1
        for t, (q, w, nm) in P.items():
            if t not in H:
                names[t] = nm
                out.append(dict(ticker=t, name=nm, etf=etf, house=house, weight=w))
                votes[t][house] -= 1
    cons = []
    for t, hv in votes.items():
        hb = sum(1 for v in hv.values() if v > 0)
        hs = sum(1 for v in hv.values() if v < 0)
        if max(hb, hs) >= 2:
            cons.append(dict(ticker=t, name=names.get(t, t), houses_buy=hb, houses_sell=hs, net=hb - hs))
    cons.sort(key=lambda c: (-abs(c['net']), -max(c['houses_buy'], c['houses_sell']), c['ticker']))
    new.sort(key=lambda r: -(r['weight'] or 0)); out.sort(key=lambda r: -(r['weight'] or 0))
    up.sort(key=lambda r: -(r['w_now'] - r['w_prev'])); down.sort(key=lambda r: r['w_now'] - r['w_prev'])
    return dict(etfs=n, asof=max(asof) if asof else None, prev_asof=min(prev_asof) if prev_asof else None,
                new=new, out=out, up=up, down=down, consensus=cons[:20])


def josa(word, a, b):
    """받침 있으면 a, 없으면 b(한글이 아니면 b)."""
    ch = (word or ' ')[-1]
    return a if '가' <= ch <= '힣' and (ord(ch) - 0xAC00) % 28 else b


def notable(r):
    lines = []
    for c in r['consensus']:
        if abs(c['net']) >= 2:
            side = '함께 늘렸다' if c['net'] > 0 else '함께 줄였다'
            lines.append('운용사 %d곳이 %s(%s) 보유를 %s.' % (max(c['houses_buy'], c['houses_sell']), c['name'], c['ticker'], side))
            break
    cnt = defaultdict(set)
    for x in r['new']:
        cnt[x['ticker']].add(x['etf'])
    wide = sorted(((len(v), t) for t, v in cnt.items() if len(v) >= 2), reverse=True)
    if wide:
        k, t = wide[0]
        nm = next(x['name'] for x in r['new'] if x['ticker'] == t)
        lines.append('ETF %d개가 %s(%s)를 새로 담았다.' % (k, nm, t))
    moves = [(x['w_now'] - x['w_prev'], x) for x in r['up'] + r['down']]
    if moves:
        d, x = max(moves, key=lambda m: abs(m[0]))
        if abs(d) >= 2.0:
            lines.append('%s %s가 %s(%s) 비중을 %.1f%%에서 %.1f%%로 %s.' % (
                x['house'], x['etf'], x['name'], x['ticker'], x['w_prev'], x['w_now'], '늘렸다' if d > 0 else '줄였다'))
    return lines[:3]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ledger', required=True)
    ap.add_argument('--date', default='')
    ap.add_argument('--if-missing', action='store_true')
    ap.add_argument('--csv', default='')
    ap.add_argument('--edition', default='', help='발행일 강제(시험용)')
    a = ap.parse_args()
    now = dt.datetime.now(KST)
    ed = a.edition or edition_day(now)
    od = os.path.join(a.ledger, 'snap', 'etf', 'us_changes'); os.makedirs(od, exist_ok=True)
    sd = os.path.join(a.ledger, 'snap', 'etf', 'us_hold'); os.makedirs(sd, exist_ok=True)
    of, sf = os.path.join(od, ed + '.json'), os.path.join(sd, 'state.json')
    if a.if_missing and os.path.exists(of):
        print('이미 있음:', of); return
    folder = a.csv
    if not folder:
        folder = tempfile.mkdtemp(prefix='us_changes_')
        collect(folder, a.date or holdings_day(now))
    snap = snapshot(folder)
    if not snap:
        print('수집 결과에 주식형 ETF의 미국 주식 보유가 없음 — 아무것도 쓰지 않음'); sys.exit(1)
    state = json.load(open(sf, encoding='utf-8')) if os.path.exists(sf) else {}
    state = update_state(state, snap)
    json.dump(state, open(sf, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    r = compare(state)
    res = dict(date=ed, asof=r['asof'], prev_asof=r['prev_asof'], etfs=r['etfs'], new=r['new'], out=r['out'],
               up=r['up'], down=r['down'], consensus=r['consensus'], notable=notable(r),
               made_at=now.strftime('%Y-%m-%d %H:%M KST'),
               note='국내 상장 주식형 액티브 ETF(미국 관련) 중 전략 주식만, 미국 주식만. 비교는 ETF마다 직전 보유일 대비'
                    '(운용사 홈페이지 TIME·ACE·KODEX는 그날, 나머지는 WiseReport라 하루 늦음). 매수·매도 권유 아님.')
    json.dump(res, open(of, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('발행일', ed, '비교 ETF', r['etfs'], '기준일', r['asof'], '←', r['prev_asof'], '신규', len(r['new']),
          '편출', len(r['out']), '비중↑', len(r['up']), '비중↓', len(r['down']), '합의', len(r['consensus']))


if __name__ == '__main__':
    main()
