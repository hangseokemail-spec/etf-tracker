"""국내 액티브 ETF의 '미국 주식' 보유 변화 — 하루 한 장 (주문 O-etf-2, 2026-11-29 선생님 지시).

트래커 화면은 폐간(11/28)이지만, 일간지 총평에 쓸 재료만 코드로 만든다(Claude 토큰 없음, 비밀값 없음).
  1) collect_active_etf.py 그대로 수집(네이버 목록·WiseReport·운용사 PDF, 한투 '공개' 종목 마스터)
     — 12/2 O-etf-3: 서버(서울)는 모든 집(TIME·ACE·KODEX·KoAct·TIGER·RISE·KIWOOM)의 그날 PDF를 받는다. 대응표에 없는
       TIGER(ISIN)·KIWOOM(코드)·KoAct(삼성액티브 목록의 fId)도 이름 머리로 찾아 받는다. 홈페이지 원천이 없는 집
       (PLUS·마이티 — 12/2 O-etf-4로 SOL·HANARO·에셋플러스는 홈페이지 원천을 더함)과 실패한 ETF만 WiseReport(하루 늦음 → late). 집마다 결과는 site_probe에.
  2) 전략 '주식' ETF의 미국 주식(STOCK) 보유만 ETF마다 '바로 앞 한국 거래일'(허브 core/calendar.json) 보유와 비교 —
     앞 거래일 보유가 빠졌거나, 원천이 바뀌었거나(홈페이지↔WiseReport), 새 보유 없이 같은 보유일이 이미 앞 호에 실렸으면
     비교하지 않는다(nocmp, 까닭 why). 사흘 넘게 수집에 안 들어온 ETF는 state에서 뺀다(dropped).
  3) 비공개 원장 seoks-ledger에 쓴다
       snap/etf/us_hold/state.json          ETF마다 직전(prev)·지금(cur) 보유 — 다음 비교용
       snap/etf/us_changes/<발행일>.json    일간지가 04:40에 읽는 한 장
사용: python3 pipeline/us_changes.py --ledger <seoks-ledger 폴더> [--date YYYY-MM-DD] [--if-missing|--if-late] [--csv 폴더]
  --if-late 그 발행일 파일이 이미 있고 하루 늦은 ETF가 없으면 건너뜀(예비 회차 21:40·03:30)
  --date   운용사 홈페이지 보유 날짜(없으면 KST 16시 뒤면 오늘, 아니면 직전 평일)
  --csv    이미 받은 수집 결과 폴더(시험용 — 수집을 건너뜀)
  --only A.B  (12/3 O-etf-5) 이 ETF 코드만 받는다(점·쉼표로 구분) — 손 실행을 짧게(예 RISE 집 컴퓨터 파일이 늦게 왔을 때 --date 그날 --only 0176E0.495940)
  --prev-date D  (12/3 O-etf-5) 원천이 WiseReport→홈페이지로 바뀐 첫날 '비교 못 함'을 풀 때: 홈페이지에서 D(앞 거래일) 보유를
           받아, state의 prev가 D이면서 WiseReport이고 cur가 홈페이지인 ETF만 prev를 홈페이지 D 값으로 바꾼 뒤 그 발행일 파일을 다시 쓴다.
           날짜 지정이 안 되는 원천(에셋플러스·마이티 — 가장 최근 하나만)은 저절로 건너뛴다.
집 컴퓨터 원천(12/3 O-etf-5, 선생님 결정 ① — RISE): 서버에서 닿지 않는 집(RISE: kbam.co.kr 시간 초과)은 석스님 컴퓨터가 받아
  비공개 원장 snap/etf/home/<집>-<YYYYMMDD>.json 으로 올린다(형식 = inbox.py 원본 형식
  {"house": "RISE", "etfs": {"<코드>": {"days": {"YYYYMMDD": [[키, CU당수량, 비중%, 평가금액]]}, "names": {키: 이름}}}}).
  서버는 그 집 홈페이지를 먼저 시도하고, 실패하거나 비면 조용히 이 파일을 홈페이지 원천(src=site)으로 쓴다(site_probe에 '집 컴퓨터 N행').
다음 길(12/28 석스님 "방법을 찾아"): 홈페이지와 집 파일에 그날 표가 없으면 FunETF → ETFro(KG제로인) 순서로 받는다(로그인 없음, 모든 ETF).
  둘 다 답하면 수량을 견준다. 둘 다 없을 때만 WiseReport로 간다. ETFro 비중은 평가금액 ÷ (NAV × 설정단위)로 계산한다. 한국거래소 사이트는 자동 수집을 금지해 쓰지 않는다(12/28).
발행일: KST 12시 전에 돌면 오늘, 뒤면 다음 날(저녁에 돌아 다음 아침 호가 읽음).
공개 저장소에는 결과를 두지 않는다(ETF·운용사·종목 이름은 비공개 원장에만).
"""
import argparse, csv, glob, json, os, re, statistics, sys, tempfile, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
KST = dt.timezone(dt.timedelta(hours=9))
MIN_W = 0.05      # 보유로 치는 비중(%) — 트래커와 같음
WSTEP = 1.0       # 비중 변화 기준(%p) — 주문서
QSTEP = 0.005     # 1CU당 수량 변화 ±0.5% — 트래커 매일 수집 기준과 같음
LEDGER = ''       # main이 채움 — 집 컴퓨터 원천(snap/etf/home)을 읽는 곳
ONLY = set()      # --prev-date 때 받을 ETF 코드만
NEWCOMERS = []    # 최근 30일 신규 ETF(결과 json newcomers)
ALL_ITEMS = []    # 네이버 목록 중 액티브 주식형 전체 — 신규 ETF 장부(newcomers.py, O-etf-신규편입 12/8)


def _norm_key(k):
    """inbox.norm_key와 같음(암호 모듈을 끌어오지 않으려고 복사)."""
    import re
    k = re.sub(r'\s+', ' ', str(k or '').strip())
    m = re.match(r'^([A-Z0-9.\-/]+) (US|UW|UN|UQ)( EQUITY)?$', k, re.I)
    if m:
        return m.group(1).upper().replace('/', '.')
    m = re.match(r'^([0-9A-Z]{6}) (KS|KQ|KP)( EQUITY)?$', k, re.I)
    if m:
        return m.group(1)
    if re.match(r'^KR7[0-9A-Z]{6}00\d$', k):
        return k[3:9]
    return k


def home_rows(code, day):
    """석스님 컴퓨터가 올린 그날 보유(snap/etf/home/*-YYYYMMDD.json) → site_grid 행. 없으면 []."""
    if not LEDGER:
        return []
    d = day.replace('-', '')
    for f in sorted(glob.glob(os.path.join(LEDGER, 'snap', 'etf', 'home', '*-%s.json' % d))):
        try:
            obj = json.load(open(f, encoding='utf-8'))
        except (OSError, ValueError):
            continue
        e = (obj.get('etfs') or {}).get(code) or {}
        rows = (e.get('days') or {}).get(d) or []
        if not rows:
            continue
        nm = {_norm_key(k): v for k, v in (e.get('names') or {}).items() if v}
        out = []
        for r in rows:
            k, q, w = _norm_key(r[0]), r[1], r[2]
            if q or w:
                out.append(dict(TRD_DT=day, AGMT_STK_CNT=q or 0, STK_NM_KOR=nm.get(k) or k, ETF_WEIGHT=w, TICKER=k, SRC='site'))
        if out:
            return out
    return []


def next_rows(code, day):
    """홈페이지와 집 파일에 그날 표가 없을 때의 다음 길: FunETF(운용사 비중) → ETFro(비중 계산). 행은 site_grid 모양, 둘 다 없으면 [].

    두 곳이 함께 답하면 종목 수와 수량을 견줘 PROBE에 남긴다. 어긋나면 날짜를 정해 받는 FunETF를 쓴다."""
    import registry as REG
    import sources as SRC
    d, why, f, k = day.replace('-', ''), [], [], []
    try:
        f = SRC.funetf_pdf(REG.isin(code), d)
        why.append('FunETF %d행' % len(f))
    except Exception as e:   # 한 길이 막혀도 다음 길로
        why.append('FunETF 실패(%s)' % (str(e)[:40] or type(e).__name__))
    try:
        k = SRC.etfro_pdf(code, d)
        why.append('ETFro %d행' % len(k))
    except Exception as e:
        why.append('ETFro 실패(%s)' % (str(e)[:40] or type(e).__name__))
    if f and k:
        qf, qk = (sorted(r['q'] or 0 for r in x if not (r['i'] or '').startswith('KRD') and '현금' not in r['n']) for x in (f, k))
        why.append('서로 같음' if len(qf) == len(qk) and all(abs(a - b) <= 0.51 for a, b in zip(qf, qk)) else '서로 다름')
    rows, src = (f, 'funetf') if f else (k, 'etfro')
    next_rows.last = ' · '.join(why)
    return [dict(TRD_DT=day, AGMT_STK_CNT=r['q'] or 0, STK_NM_KOR=r['n'] or r['k'], ETF_WEIGHT=r['w'], TICKER=r['k'], ISIN=r['i'], SRC=src)
            for r in rows if (r['q'] or r['w'])]


next_rows.last = ''
# NH-Amundi 홈페이지는 robots.txt가 /api/ 자동 수집을 막는다(12/28 확인) → 홈페이지를 부르지 않고 다음 길로 받는다.
NO_SITE = ('HANARO',)


def holdings_day(now):
    d = now.date()
    if now.hour < 16:
        d -= dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


CLOSED = set()   # 한국 휴장일(허브 core/calendar.json kr.closed) — main에서 채움


def prev_bday(d):
    """d(YYYY-MM-DD) 바로 앞 한국 거래일."""
    x = dt.date.fromisoformat(d) - dt.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in CLOSED:
        x -= dt.timedelta(days=1)
    return x.isoformat()


def edition_day(now):
    d = now.date() + (dt.timedelta(days=1) if now.hour >= 12 else dt.timedelta(0))
    return d.isoformat()


PROBE = {}   # 코드 → 운용사 홈페이지 결과(행 수 또는 실패 까닭) — 출력 site_probe에


def koact_catalog():
    """삼성액티브 KoAct 전체 목록에서 종목코드 → fId (대응표에 없는 새 KoAct용). 못 받으면 빈 dict."""
    import sources as SRC
    out = {}
    for page in range(1, 11):
        try:
            j = json.loads(SRC.http('https://www.samsungactive.co.kr/api/v1/product/etf.do?pageNo=%d' % page, timeout=20))
        except Exception as e:   # 목록을 못 받으면 대응표만 쓴다
            PROBE['_koact_catalog'] = type(e).__name__
            break
        rows = j.get('etfs') or (j.get('data') or {}).get('etfs') or []
        if not rows:
            break
        new = 0
        for r in rows:
            c, f = str(r.get('stkTicker') or '').strip(), r.get('fId')
            if c and f and c not in out:
                out[c] = f; new += 1
        if not new:
            break
    return out


def ace_catalog():
    """한국투자 ACE 전체 펀드 목록에서 ISIN → 펀드코드 (대응표에 없는 새 ACE용, O-etf-신규편입 12/8). 못 받으면 빈 dict."""
    import sources as SRC
    try:
        j = json.loads(SRC.http('https://papi.aceetf.co.kr/api/funds?size=500', timeout=20))
    except Exception as e:
        PROBE['_ace_catalog'] = type(e).__name__
        return {}
    rows = j.get('data') if isinstance(j, dict) else j
    if isinstance(rows, dict):
        rows = rows.get('content') or rows.get('list') or []
    return {str(r.get('stockCd') or '').strip(): r.get('fundCd') for r in (rows or []) if r.get('stockCd') and r.get('fundCd')}


def collect(out, day):
    import collect_active_etf as C
    import registry as REG
    import sources as SRC
    # 서버는 한국(서울)이라 해외 IP를 막던 TIGER·KoAct·RISE·KIWOOM도 닿는다 → 모든 집의 그날 보유(O-etf-3, 12/2)
    C.KR_CLOSED = CLOSED   # 하루 앞 기준일 받기의 '바로 앞 거래일'(같은 집합 — main이 채움)
    C.SITE_HOUSES = [h for h in (os.environ.get('US_SITE_HOUSES') or ','.join(REG.HOUSES)).split(',') if h]
    brand = {}
    orig_list = C.etf_list

    def etf_list():
        items = orig_list()
        for i in items:
            brand[i['itemcode']] = (i.get('itemname') or '').split(' ')[0]
        if not ONLY:
            ALL_ITEMS[:] = [i for i in items if C.is_equity_active(i)]
        if ONLY:   # --prev-date: 고칠 ETF만 받는다(전부 받으면 KODEX 429 대기 등으로 60분을 넘김 — 12/3 04:22 서버 시간 초과)
            items = [i for i in items if i['itemcode'] in ONLY]
        return items
    C.etf_list = etf_list
    kcat, acat = {}, {}
    orig_src = REG.source_of

    def source_of(code):
        h, p = orig_src(code)
        if h:
            return h, p
        b = brand.get(code)
        if b == 'TIGER':
            return 'TIGER', REG.isin(code)          # 미래에셋은 ISIN만 있으면 된다
        if b == 'KIWOOM':
            return 'KIWOOM', code
        if b == 'SOL':
            return 'SOL', code                      # 신한은 상장코드로 펀드코드를 검색(sources.sol_fund) — 12/2 O-etf-4
        if b == 'KoAct':
            if not kcat and '_koact_catalog' not in PROBE:
                kcat.update(koact_catalog() or {'_': None})
            if kcat.get(code):
                return 'KoAct', kcat[code]
        if b == 'ACE':   # 새 ACE는 펀드 목록 API로 펀드코드를 찾는다(O-etf-신규편입 12/8)
            if not acat and '_ace_catalog' not in PROBE:
                acat.update(ace_catalog() or {'_': None})
            f = acat.get(REG.isin(code))
            if f:
                return 'ACE', f
        return None, None
    REG.source_of = source_of
    collect.source_of = source_of
    orig_fetch = SRC.fetch

    def fetch(house, param, d, retries=4):
        try:
            echo, rows = orig_fetch(house, param, d, retries)
        except RuntimeError as e:
            fetch.last = '%s 실패(%s)' % (house, e)
            raise
        fetch.last = '%s %d행%s' % (house, len(rows or []), '' if (echo is None or echo == d) else ' 날짜 %s' % echo)
        return echo, rows
    fetch.last = ''
    SRC.fetch = fetch
    orig_grid = C.site_grid

    def site_grid(code, d):
        """홈페이지 → 집 컴퓨터 파일 → FunETF → ETFro → (빈 목록이면 collect가 WiseReport). 하루 앞 표는 뒤의 길에 그날 표가 없을 때만 쓴다."""
        g = first_grid(code, d)
        if g and g[0].get('TRD_DT') == d:
            return g
        late = home_rows(code, d) if g else []
        if late:
            PROBE[code] = '집 컴퓨터 그날 %d행(홈페이지는 %s)' % (len(late), g[0]['TRD_DT'])
            return late
        k = next_rows(code, d)
        why = PROBE.get(code) or ''
        PROBE[code] = ('다음 길 그날 %d행 [%s] (%s)' % (len(k), next_rows.last, why)) if k else ('%s / %s' % (why, next_rows.last))
        return k or g

    def first_grid(code, d):
        h, _ = source_of(code)
        if not h or h in NO_SITE:
            g = home_rows(code, d) if h not in NO_SITE else []   # HANARO 집 파일은 날짜가 하루 이르게 적혀 있어 쓰지 않는다
            PROBE[code] = ('집 컴퓨터 그날 %d행' % len(g)) if g else '홈페이지 안 씀(%s)' % (brand.get(code) or '?')
            return g
        fetch.last = ''
        g = orig_grid(code, d)
        if g and g[0].get('TRD_DT') and g[0]['TRD_DT'] != d:
            PROBE[code] = '하루 앞 기준일 %s %d행(홈페이지)' % (g[0]['TRD_DT'], len(g))
        else:
            PROBE[code] = ('그날 %d행' % len(g)) if g else (fetch.last or '%s 자료 없음' % h)
        if not g:   # 서버에서 실패해도 조용히 — 석스님 컴퓨터가 올린 그날 보유가 있으면 그것을 홈페이지 원천으로(12/3 O-etf-5)
            g = home_rows(code, d)
            if g:
                PROBE[code] = '집 컴퓨터 그날 %d행(서버: %s)' % (len(g), fetch.last or '자료 없음')
        return g
    C.site_grid = site_grid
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


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'listing_fix.json'), encoding='utf-8') as _f:
    LISTING_FIX = json.load(_f)['fix']
DR = re.compile(r'\b(ADR|ADS|SPON\w*)\b', re.I)
CLS = re.compile(r'\bCL(?:ASS)?[\s.-]*([A-C])\b', re.I)
CLS_OF = {'BRK/A': 'A', 'GOOG': 'C', 'FOX': 'B'}


def true_listing(code, ticker, raw=''):
    """이름만 보고 잘못 맞은 상장·주식 종류를 바로잡는다. None = 미국 상장 아님.
    원문이 예탁증서라고 적었거나 주식 종류가 맞은 티커와 같으면 그대로 믿는다."""
    fix = LISTING_FIX.get(code) or {}
    if ticker not in fix:
        return ticker
    c = CLS.search(raw or '')
    said = bool(c and c.group(1).upper() == CLS_OF.get(ticker)) if fix[ticker] else bool(DR.search(raw or ''))
    return ticker if said else fix[ticker]


def fix_state(state):
    """앞뒤 보유(prev·cur)를 함께 바로잡는다. 한쪽만 고치면 팔고 산 것처럼 보인다. 바꾼 줄 수를 돌려준다."""
    n = 0
    for code in LISTING_FIX:
        for part in ('prev', 'cur'):
            h = ((state.get(code) or {}).get(part) or {}).get('h') or {}
            for t in [t for t in h if t in LISTING_FIX[code]]:
                v, new = h.pop(t), LISTING_FIX[code][t]
                n += 1
                if not new:
                    continue
                o = h.get(new)
                h[new] = [v[0] + (o[0] if o else 0), None if v[1] is None or (o and o[1] is None) else round(v[1] + (o[1] if o else 0), 3),
                          o[2] if o else NAME_KR.get(new, new)]
    return n


NAME_KR = {'BRK/B': '버크셔 해서웨이 B', 'GOOGL': '알파벳 A', 'FOXA': '폭스 A'}


def snapshot(folder):
    etfs = {r['etf_code']: r for r in latest(folder, 'dim_etf')}
    snap = {}
    for r in latest(folder, 'fact_pdf_daily'):
        e = etfs.get(r['etf_code'])
        if not e or e.get('strategy') != '주식' or r.get('instrument') != 'STOCK' or not r.get('ticker'):
            continue
        tk = true_listing(r['etf_code'], r['ticker'], r.get('raw_name'))
        if not tk:
            continue
        q, w = fnum(r.get('cu_qty')) or 0.0, fnum(r.get('weight_pct'))
        if w is not None and w < MIN_W:
            continue
        if not q and not w:
            continue
        s = snap.setdefault(r['etf_code'], dict(date=r.get('source_date') or e.get('source_date'), name=e['etf_name'],
                                                house=e.get('house') or e.get('brand'), src=e.get('holdings_src'), h={}))
        if 'country' not in s and e.get('ctry_json'):   # 미국 상장이 아닌 보유의 나라별 비중(O-etf-나라비중 12/8, collect_active_etf.ctry_of)
            try:
                s['country'] = json.loads(e['ctry_json'])
            except ValueError:
                pass
        nm = r.get('security_name_kr') or r.get('security_name_en') or r['raw_name']
        if tk != r['ticker']:
            nm = NAME_KR.get(tk, nm)
        old = s['h'].get(tk)
        if old:   # 같은 티커가 두 줄(종류주 등)이면 더한다
            old[0] += q
            old[1] = None if (old[1] is None or w is None) else round(old[1] + w, 3)
        else:
            s['h'][tk] = [q, None if w is None else round(w, 3), nm]
    return snap


SRC_RANK = {'site': 3, 'funetf': 2, 'etfro': 1, 'krx': 1}   # 같은 날이면 높은 원천이 남는다(WiseReport 0)
CALC = ('etfro', 'krx')                       # 비중을 우리가 계산한 원천. krx는 12/28 하루치에만 남아 있다(거래소가 자동 수집을 금지해 더는 받지 않음)
SAME_DAY = ('site', 'funetf', 'etfro', 'krx')          # 그날 표를 주는 원천 — 수량이 서로 같아 비교할 수 있다


def update_state(state, snap, today):
    """snap을 state에 넣고, 사흘 넘게 안 들어온 ETF(수집 범위에서 빠짐 — 예: 11/30 미국 비중 50% 규칙)는 state에서 뺀다."""
    dropped = []
    for code in list(state):
        cur = (state[code] or {}).get('cur') or {}
        if code not in snap and cur.get('date') and (dt.date.fromisoformat(today) - dt.date.fromisoformat(cur['date'])).days > 3:
            dropped.append(dict(code=code, name=cur.get('name'), last=cur.get('date')))
            del state[code]
    for code, s in snap.items():
        e = state.get(code) or {}
        cur = e.get('cur')
        if cur and s['date'] and cur.get('date') and s['date'] > cur['date']:
            e['prev'] = cur
        elif cur and s['date'] and cur.get('date') and s['date'] < cur['date']:
            continue   # 더 옛날 자료가 들어오면 무시
        elif cur and s['date'] == cur.get('date') and SRC_RANK.get(cur.get('src'), 0) > SRC_RANK.get(s.get('src'), 0):
            continue   # 같은 날을 홈페이지 원천으로 이미 받았으면 WiseReport로 덮지 않는다(다시 돌 때 홈페이지가 실패해도 — 12/3 O-etf-5)
        e['cur'] = s
        state[code] = e
    return state, dropped


def compare(state, ed=''):
    new, out, up, down, asof, prev_asof = [], [], [], [], [], []
    dates, nocmp = [], []
    votes = defaultdict(lambda: defaultdict(int))   # ticker → house → +산 ETF수 −판 ETF수
    names = {}
    n = 0
    top = max(((e.get('cur') or {}).get('date') or '' for e in state.values()), default='')
    for code, e in sorted(state.items()):
        cur, prev = e.get('cur'), e.get('prev')
        if not cur:
            continue
        late = bool(cur.get('date') and top and cur['date'] < top)
        row = dict(code=code, name=cur.get('name'), house=cur.get('house'), date=cur.get('date'), src=cur.get('src'),
                   prev=(prev or {}).get('date'), late=late)
        # 비교는 '바로 앞 거래일' 보유와만(O-etf-3). 앞 거래일 보유가 빠졌으면 이틀치가 섞이므로 비교하지 않는다.
        ok = bool(prev and cur.get('date') and prev.get('date') and prev['date'] == prev_bday(cur['date']))
        why = '앞 보유 없음' if not prev else ('앞 거래일(%s) 보유 빠짐' % prev_bday(cur['date']))
        same = prev and prev.get('src') in SAME_DAY and cur.get('src') in SAME_DAY
        mixed = bool(ok and same and (prev['src'] in CALC) != (cur['src'] in CALC))
        if ok and not same and prev.get('src') and cur.get('src') and prev['src'] != cur['src']:
            # 홈페이지(티커·운용사 비중)와 WiseReport(이름 맞춤·계산 비중)는 같은 보유도 다르게 나와 거짓 변화가 생긴다(12/2 확인)
            ok, why = False, '원천 바뀜(%s→%s) — 이날은 비교하지 않음' % (prev['src'], cur['src'])
        rep = e.get('rep') or []
        if ok and len(rep) == 2 and rep[0] == cur['date'] and ed and rep[1] != ed:
            ok, why = False, '새 보유 없음 — 이 보유일 변화는 %s 호에 이미 실림' % rep[1]
        e['cmp'] = 'ok' if ok else 'nocmp'
        row['cmp'] = e['cmp']
        dates.append(row)
        if not ok:
            nocmp.append(dict(code=code, name=cur.get('name'), date=cur.get('date'), prev=(prev or {}).get('date'), why=why))
            continue
        if ed:
            e['rep'] = [cur['date'], ed]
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
                new.append(dict(ticker=t, name=nm, etf=etf, house=house, weight=w, late=late))
                votes[t][house] += 1
                continue
            pq, pw = P[t][0] * k, P[t][1]
            if w is not None and pw is not None and not mixed:   # 계산한 비중은 홈페이지 비중과 견주지 않는다(수량은 견줌)
                if w - pw >= WSTEP:
                    up.append(dict(ticker=t, name=nm, etf=etf, house=house, w_prev=pw, w_now=w, late=late))
                elif w - pw <= -WSTEP:
                    down.append(dict(ticker=t, name=nm, etf=etf, house=house, w_prev=pw, w_now=w, late=late))
            if pq and q:
                if q / pq > 1 + QSTEP:
                    votes[t][house] += 1
                elif q / pq < 1 - QSTEP:
                    votes[t][house] -= 1
        for t, (q, w, nm) in P.items():
            if t not in H:
                names[t] = nm
                out.append(dict(ticker=t, name=nm, etf=etf, house=house, weight=w, late=late))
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
                new=new, out=out, up=up, down=down, consensus=cons[:20], dates=dates, nocmp=nocmp, top=top)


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
    ap.add_argument('--if-late', action='store_true', help='그 발행일 파일이 있고 하루 늦은 ETF가 없으면 건너뜀(예비 회차)')
    ap.add_argument('--calendar', default=os.path.join(os.environ.get('RUNNER_HUB', ''), 'core', 'calendar.json'),
                    help='허브 core/calendar.json(한국 휴장일) — 없으면 주말만 뺀다')
    ap.add_argument('--csv', default='')
    ap.add_argument('--recompute', action='store_true', help='수집 없이 state로 그 발행일 파일만 다시 계산(규칙을 고친 뒤)')
    ap.add_argument('--edition', default='', help='발행일 강제(시험용)')
    ap.add_argument('--only', default='', help='이 ETF 코드만 받음(쉼표나 점으로 구분 — 깨우기 파일 인자용, 12/3 O-etf-5)')
    ap.add_argument('--prev-date', default='', help='홈페이지 D 보유로 WiseReport였던 prev를 바꿈(원천 바뀐 첫날 비교 풀기, 12/3 O-etf-5)')
    a = ap.parse_args()
    global LEDGER
    LEDGER = os.path.abspath(a.ledger)
    if a.only:
        import re as _re
        ONLY.update(x for x in _re.split(r'[,.\s]+', a.only) if x)
    now = dt.datetime.now(KST)
    ed = a.edition or edition_day(now)
    od = os.path.join(a.ledger, 'snap', 'etf', 'us_changes'); os.makedirs(od, exist_ok=True)
    sd = os.path.join(a.ledger, 'snap', 'etf', 'us_hold'); os.makedirs(sd, exist_ok=True)
    of, sf = os.path.join(od, ed + '.json'), os.path.join(sd, 'state.json')
    if a.if_missing and os.path.exists(of):
        print('이미 있음:', of); return
    if a.if_late and os.path.exists(of):
        try:
            old = json.load(open(of, encoding='utf-8'))
        except ValueError:
            old = {}
        if old.get('counts') and not old['counts'].get('late'):
            print('하루 늦은 ETF 없음 — 건너뜀:', of); return
    try:
        CLOSED.update((json.load(open(a.calendar, encoding='utf-8')).get('kr') or {}).get('closed') or {})
    except (OSError, ValueError):
        print('달력 없음 — 주말만 빼고 앞 거래일을 잡는다')
    state = json.load(open(sf, encoding='utf-8')) if os.path.exists(sf) else {}
    fix_state(state)
    if a.recompute:
        old = json.load(open(of, encoding='utf-8')) if os.path.exists(of) else {}
        PROBE.update(old.get('site_probe') or {})
        dropped = old.get('dropped') or []
    else:
        folder = a.csv
        if a.prev_date:
            want = set(ONLY)
            ONLY.clear()
            ONLY.update(c for c, e in state.items()
                        if ((e or {}).get('prev') or {}).get('date') == a.prev_date
                        and ((e or {}).get('prev') or {}).get('src') not in SAME_DAY and ((e or {}).get('cur') or {}).get('src') in SAME_DAY)
            if want:
                ONLY.intersection_update(want)
            print('앞날로 고칠 후보:', len(ONLY), ' '.join(sorted(ONLY)))
            if not ONLY:
                print('고칠 ETF 없음 — 끝'); return
        if not folder:
            folder = tempfile.mkdtemp(prefix='us_changes_')
            collect(folder, a.prev_date or a.date or holdings_day(now))
        snap = snapshot(folder)
        if not snap:
            print('수집 결과에 주식형 ETF의 미국 주식 보유가 없음 — 아무것도 쓰지 않음'); sys.exit(1)
        if a.prev_date:
            old = json.load(open(of, encoding='utf-8')) if os.path.exists(of) else {}
            keep = dict(old.get('site_probe') or {})
            for k, v in PROBE.items():
                keep[k] = keep.get(k, '') + (' / 앞날 %s: %s' % (a.prev_date, v))
            PROBE.clear(); PROBE.update(keep)
            dropped = old.get('dropped') or []
            fixed = []
            for code, sn in snap.items():
                e = state.get(code) or {}
                pv, cu = e.get('prev') or {}, e.get('cur') or {}
                if (sn.get('date') == a.prev_date and sn.get('src') in SAME_DAY and pv.get('date') == a.prev_date
                        and pv.get('src') not in SAME_DAY and cu.get('src') in SAME_DAY):
                    e['prev'] = sn
                    fixed.append(code)
            print('앞날 보유를 홈페이지 값으로 바꾼 ETF:', len(fixed), ' '.join(sorted(fixed)))
        else:
            if ONLY:   # --only: 받은 ETF만 바뀌므로 나머지 집 결과(site_probe)는 앞 판 것을 그대로 둔다
                old = json.load(open(of, encoding='utf-8')) if os.path.exists(of) else {}
                keep = dict(old.get('site_probe') or {}); keep.update(PROBE); PROBE.clear(); PROBE.update(keep)
            state, dropped = update_state(state, snap, a.date or holdings_day(now))
            if ALL_ITEMS and not ONLY:   # 신규 ETF 장부(O-etf-신규편입 12/8) — 실패해도 판은 그대로
                try:
                    import newcomers as NEWC
                    NEWCOMERS[:] = NEWC.update(LEDGER, ALL_ITEMS, latest(folder, 'dim_etf'), snap, PROBE,
                                               a.date or holdings_day(now), getattr(collect, 'source_of', None))
                except Exception as e:
                    print('신규 ETF 장부 실패(판은 그대로):', type(e).__name__, e)
    if not NEWCOMERS:   # 예비 회차·다시 계산이면 장부에서 읽기만
        try:
            import newcomers as NEWC
            bk = json.load(open(os.path.join(LEDGER, 'snap', 'etf', 'universe', 'seen.json'), encoding='utf-8'))
            NEWCOMERS[:] = NEWC.recent(bk, a.date or holdings_day(now))
        except (OSError, ValueError, ImportError):
            pass
    r = compare(state, ed)
    json.dump(state, open(sf, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    same = sum(1 for x in r['dates'] if not x['late'])
    late = [x for x in r['dates'] if x['late']]
    counts = dict(total=len(r['dates']), same_day=same, late=len(late), nocmp=len(r['nocmp']), compared=r['etfs'],
                  site=sum(1 for x in r['dates'] if x['src'] == 'site'))
    probe = {k: v for k, v in PROBE.items()}
    res = dict(date=ed, asof=r['asof'], prev_asof=r['prev_asof'], etfs=r['etfs'], new=r['new'], out=r['out'],
               up=r['up'], down=r['down'], consensus=r['consensus'], notable=notable(r),
               counts=counts, headline='그날(%s) 보유 %d개 · 하루 늦음 %d개 · 비교 못 함 %d개' % (r['top'], same, len(late), len(r['nocmp'])),
               late=[dict(code=x['code'], name=x['name'], date=x['date'], src=x['src'], why=probe.get(x['code'], '')) for x in late],
               nocmp=r['nocmp'], dropped=dropped, etf_dates=r['dates'], site_probe=probe, newcomers=NEWCOMERS,
               made_at=now.strftime('%Y-%m-%d %H:%M KST'),
               note='국내 상장 주식형 액티브 ETF(미국 관련) 중 전략 주식만, 미국 주식만. 비교는 ETF마다 바로 앞 한국 거래일 보유 대비'
                    '(앞 거래일 보유가 빠진 ETF는 비교하지 않고 nocmp에). 보유는 운용사 홈페이지 그날 자료가 먼저, 없거나 늦으면 FunETF, ETFro(KG제로인, 비중은 계산값) 그날 자료, 그것도 없을 때만 '
                    'WiseReport(하루 늦음 — late, 행마다 late 표시). 매수·매도 권유 아님.')
    json.dump(res, open(of, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(res['headline'])
    if NEWCOMERS:
        print('신규 ETF(30일):', ' · '.join('%s %s %s' % (x['code'], x['name'], x['status']) for x in NEWCOMERS))
    print('발행일', ed, '비교 ETF', r['etfs'], '기준일', r['asof'], '←', r['prev_asof'], '신규', len(r['new']),
          '편출', len(r['out']), '비중↑', len(r['up']), '비중↓', len(r['down']), '합의', len(r['consensus']))


if __name__ == '__main__':
    main()
