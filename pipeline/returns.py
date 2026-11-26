"""기간 수익률 — 한투 API 일봉(종가) + 분배금으로 계산.

비교 기준(벤치마크)은 국내 상장 추종 ETF의 원화 수익률을 쓴다.
국내 액티브 ETF와 환율·거래 시간이 같아서 공정하게 비교된다.
  QQQ  ← 133690 TIGER 미국나스닥100
  SPY  ← 360750 TIGER 미국S&P500
  코스피200 ← 069500 KODEX 200
  코스닥150 ← 229200 KODEX 코스닥150
수익률 = 수정종가 기준 총수익. 한투 일봉의 수정주가가 이미 분배락을 반영하므로 분배금을 따로 더하지 않는다
(ETF CHECK '시장가 토탈리턴'과 같은 값 — 2026-11-24 TIME 미국나스닥100액티브·KODEX 미국배당커버드콜액티브로 대조).
"""
import datetime

BENCH = {'QQQ': '133690', 'SPY': '360750'}   # 미국 상황 추적용이라 국내 지수는 뺌(2026-11-25)
CAL_CODE = '069500'   # 한국 거래일 달력용(KODEX 200) — 수익률 비교에는 안 씀
PERIODS = ['1D', '1W', '1M', '3M', 'YTD', '1Y', '3Y', '5Y']
START = '20201101'


def _d(s):
    return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:]))


def _s(d):
    return d.strftime('%Y%m%d')


def update_prices(k, codes, store, today):
    """store['px'][code] = {YYYYMMDD: 종가}. 처음엔 2020-11부터, 다음부터는 최근 10일만."""
    px = store.setdefault('px', {})
    calls = 0
    # 장 마감(15:40) 전에는 오늘 봉이 '지금 가격'이라 종가가 아니다 → 어제까지만 쓴다
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    if today == now.strftime('%Y%m%d') and (now.hour, now.minute) < (15, 40):
        last = _s(_d(today) - datetime.timedelta(days=1))
        for v in px.values():
            v.pop(today, None)
    else:
        last = today
    for code in codes:
        have = px.setdefault(code, {})
        start = (_s(_d(max(have)) - datetime.timedelta(days=10)) if have else START)
        end = last
        while True:
            d = k.daily_chart(code, start, end)
            calls += 1
            rows = (d or {}).get('output2') or []
            got = [(r.get('stck_bsop_date'), r.get('stck_clpr')) for r in rows if r.get('stck_bsop_date')]
            for dt, c in got:
                try:
                    v = float(c)
                except (TypeError, ValueError):
                    continue
                if v > 0:
                    have[dt] = v
            if len(got) < 95:           # 상장일 이전까지 다 받음
                break
            oldest = min(dt for dt, _ in got)
            if oldest <= start:
                break
            end = _s(_d(oldest) - datetime.timedelta(days=1))
    return calls


def update_divs(k, codes, store, today):
    """store['dv'][code] = [[기준일, 1좌당 분배금], ...] — 예탁원 배당일정."""
    dv = store.setdefault('dv', {})
    full = store.get('dv_full') != today[:6]          # 한 달에 한 번은 처음부터 다시
    calls, found = 0, 0
    for code in codes:
        start = START if (full or code not in dv) else _s(_d(today) - datetime.timedelta(days=120))
        d = k.dividend(code, start, today)
        calls += 1
        if d is None:
            continue
        rows = d.get('output1') or []
        if isinstance(rows, dict):
            rows = [rows]
        cur = {r[0]: r[1] for r in dv.get(code, [])}
        for r in rows:
            rec = (r.get('record_date') or '').replace('/', '').replace('-', '')
            try:
                amt = float(r.get('per_sto_divi_amt') or 0)
            except ValueError:
                amt = 0
            if len(rec) == 8 and amt > 0:
                cur[rec] = amt
        dv[code] = sorted([[a, b] for a, b in cur.items()])
        found += 1 if dv[code] else 0
    if full:
        store['dv_full'] = today[:6]
    return calls, found


def tr_series(px, divs):
    """총수익 지수 (날짜순 리스트 [(날짜, 지수)])."""
    ds = sorted(px)
    if not ds:
        return []
    exd = {}
    for rec, amt in divs or []:   # 분배락일 = 기준일 직전 거래일
        prev = [d for d in ds if d < rec]
        if prev:
            exd[prev[-1]] = exd.get(prev[-1], 0) + amt
    out, idx = [(ds[0], 1.0)], 1.0
    for a, b in zip(ds, ds[1:]):
        idx *= (px[b] + exd.get(b, 0)) / px[a]
        out.append((b, idx))
    return out


def base_date(last, p):
    L = _d(last)
    if p == '1W':
        return L - datetime.timedelta(days=7)
    if p == 'YTD':
        return datetime.date(L.year - 1, 12, 31)
    months = {'1M': 1, '3M': 3, '1Y': 12, '3Y': 36, '5Y': 60}[p]
    y, m = divmod(L.month - 1 - months, 12)
    y += L.year
    m += 1
    day = min(L.day, [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return datetime.date(y, m, day)


def perf(series, asof=None):
    """{기간: 수익률%} — 기준일보다 자료가 늦게 시작하면 None."""
    if len(series) < 2:
        return {p: None for p in PERIODS}
    if asof:
        series = [x for x in series if x[0] <= asof] or series
    ds = [d for d, _ in series]
    val = dict(series)
    last = ds[-1]
    out = {'1D': round((val[last] / val[ds[-2]] - 1) * 100, 2)}
    for p in PERIODS[1:]:
        b = _s(base_date(last, p))
        before = [d for d in ds if d <= b]
        if not before or (p != 'YTD' and _d(ds[0]) > _d(b) + datetime.timedelta(days=6)):
            out[p] = None
            continue
        if p == 'YTD' and ds[0] > b:
            out[p] = None
            continue
        out[p] = round((val[last] / val[before[-1]] - 1) * 100, 2)
    return out


def compute(store, codes, asof=None):
    """{code: {'asof':날짜, 기간: %}} + 벤치마크. asof를 주면 그날 종가까지만 쓴다(지난 날 다시 보기)."""
    px, dv = store.get('px', {}), store.get('dv', {})
    res = {}
    for code in set(codes) | set(BENCH.values()):
        s = tr_series(px.get(code, {}), None)   # 수정주가에 분배가 이미 들어 있음
        if s and asof:
            s = [x for x in s if x[0] <= asof]
        if s:
            r = perf(s)
            r['asof'] = s[-1][0]
            r['tr'] = True
            res[code] = r
    return res
