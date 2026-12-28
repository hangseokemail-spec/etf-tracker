"""국내 상장 '미국 주식과 연관된' 주식형 액티브 ETF 일일 수집기(미국 상황 추적용, 2026-11-25 범위 결정).

  1) 네이버 ETF 전체 목록 → 이름에 '액티브', 채권·혼합·TDF·원자재 제외, 미국 관련(이름에 '미국' 또는 미국 비중 40%↑)만
  2) ETF별 메타데이터(운용사·비교지수·순자산·국가/자산 비중) → 국내/해외 구분(한국 비중 50% 기준)
  3) ETF별 CU당 구성종목 전체(WiseReport)
  4) 해외: 한투 미국 종목 마스터로 티커 매칭·비중 추정 / 국내: 와이즈리포트 비중 그대로, 이름→종목코드
  5) CSV 저장: dim_etf / fact_pdf_daily / dim_security / unmatched_names
사용: python3 collect_active_etf.py --out ./data   (요청 간격 0.45초, 총 5~7분)
"""
import argparse, csv, io, json, os, re, time, zipfile, collections, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (personal research; daily once)'}
def get(url, enc='utf-8', retries=4):
    for i in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
                b = r.read()
                return b if enc is None else b.decode(enc, errors='replace')
        except Exception:
            time.sleep(min(30, 3 * 2 ** i))   # 3, 6, 12, 24초 쉬고 다시
    raise RuntimeError('fetch failed: ' + url)

def etf_list():
    raw = get('https://finance.naver.com/api/sise/etfItemList.nhn?etfType=0&targetColumn=market_sum&sortOrder=desc', enc='cp949')
    return json.loads(raw)['result']['etfItemList']

def analysis(code):
    return json.loads(get('https://m.stock.naver.com/api/stock/%s/etfAnalysis' % code))

# 운용사 홈페이지의 그날 보유(PDF) — WiseReport보다 하루 빠르다(11/28 확인: ACE 11/26 수량 = WiseReport 11/26 수량).
# 깃허브 러너(해외 IP)에서 닿는 곳만 쓴다. TIGER·KoAct·RISE·KIWOOM은 막혀서 WiseReport로 채운다.
SITE_HOUSES = [h for h in (os.environ.get('SITE_HOUSES') or 'TIME,ACE,KODEX').split(',') if h]

def site_grid(code, day):
    """그날(YYYY-MM-DD) 운용사 PDF를 WiseReport 행 모양으로. 없으면 []."""
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import registry as REG, sources as SRC
    house, param = REG.source_of(code)
    d = day.replace('-', '')
    if house and house not in SITE_HOUSES:   # 러너가 못 닿는 집: 한국 서버가 우편함으로 보낸 그날 자료(data/hist)
        import vault
        h = vault.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'hist', code + '.json'),
                       os.environ.get('SITE_PASSWORD') or '', None) or {}
        rows = (h.get('days') or {}).get(d) or []
        nm = h.get('names') or {}
        return [dict(TRD_DT=day, AGMT_STK_CNT=q or 0, STK_NM_KOR=nm.get(k) or k, ETF_WEIGHT=w, TICKER=k, SRC='site')
                for k, q, w, v in rows if (q or w)]
    if house not in SITE_HOUSES:
        return []
    try:
        echo, rows = SRC.fetch(house, param, d, retries=2)
    except RuntimeError:
        return []
    if not rows:
        return []
    used = day
    if echo is not None and echo != d:
        # 하루 앞 기준일 받기(12/10 O-etf-빈4곳): SITE_LATE_OK 집은 사이트 기준일이 바로 앞 한국 거래일이면 그 보유를 그 날짜로 쓴다
        # (WiseReport와 같은 하루 늦음이지만 원천이 홈페이지로 이어져 '원천 바뀜' 비교 빠짐이 없다). 그보다 옛날이거나 다른 집은 예전처럼 버림.
        e = '%s-%s-%s' % (echo[:4], echo[4:6], echo[6:]) if re.match(r'^\d{8}$', echo or '') else ''
        if house not in SITE_LATE_OK or not e or e != prev_kr_bday(day):
            return []
        used = e
    return [dict(TRD_DT=used, AGMT_STK_CNT=r['q'] or 0, STK_NM_KOR=r['n'] or r['k'], ETF_WEIGHT=r['w'], TICKER=r['k'], ISIN=r.get('i') or '', SRC='site')
            for r in rows if (r['q'] or r['w'])]


SITE_LATE_OK = set(h for h in (os.environ.get('SITE_LATE_OK') or 'HANARO').split(',') if h)
KR_CLOSED = set()   # 한국 휴장일 — us_changes가 허브 core/calendar.json으로 채움(비면 주말만 건너뜀)


def prev_kr_bday(day):
    """day(YYYY-MM-DD) 바로 앞 한국 거래일."""
    import datetime as _dt
    x = _dt.date.fromisoformat(day) - _dt.timedelta(days=1)
    while x.weekday() >= 5 or x.isoformat() in KR_CLOSED:
        x -= _dt.timedelta(days=1)
    return x.isoformat()

# O-etf-나라비중(12/8): 미국 상장(미국 종목 마스터에 맞은 것)이 아닌 보유를 나라별로 — 화면 원형 그래프의 회색 칸을 실제 나라로.
# 미국 상장분은 화면이 본사 나라로 나누므로 여기서는 세지 않는다. 나라는 ISIN 앞 두 글자 → 없으면 블룸버그식 거래소 꼬리 → 그래도 없으면 '?'.
_EXCH_CC = {'TT': 'TW', 'JP': 'JP', 'JT': 'JP', 'HK': 'HK', 'CH': 'CN', 'C1': 'CN', 'C2': 'CN', 'KS': 'KR', 'KQ': 'KR',
            'NA': 'NL', 'GY': 'DE', 'GR': 'DE', 'LN': 'GB', 'FP': 'FR', 'SW': 'CH', 'SE': 'CH', 'SS': 'SE', 'CN': 'CA', 'CT': 'CA',
            'AU': 'AU', 'IM': 'IT', 'SM': 'ES', 'DC': 'DK', 'FH': 'FI', 'NO': 'NO', 'IT': 'IL', 'SP': 'SG', 'IN': 'IN', 'IB': 'IN', 'ID': 'IE', 'BB': 'BE'}

def ctry_of(r, x):
    kd = r['instrument']
    if kd in ('STOCK', 'ETF'):
        return None
    if kd in ('KR_STOCK', 'KR_ETF', 'KR_FUND', 'KR_OTHER'):
        return 'KR'
    if kd == 'CASH':
        return 'CASH'
    if kd in ('FUTURE', 'OPTION', 'BOND', 'ETN'):
        return 'ETC'
    for isin in (x.get('ISIN'), x.get('TICKER')):   # ACE처럼 티커 없는 종목은 키가 곧 ISIN(CNE100001VW3)
        isin = str(isin or '').strip().upper()
        if re.match(r'^[A-Z]{2}[A-Z0-9]{9}[0-9]$', isin):
            return isin[:2]
    m = re.search(r'\s([A-Z][A-Z0-9])(?:\s+EQUITY)?$', str(x.get('TICKER') or '').strip().upper())
    if m and m.group(1) in _EXCH_CC:
        return _EXCH_CC[m.group(1)]
    if re.match(r'^[0-9A-Z]{6}$', str(x.get('TICKER') or '')) and re.match(r'^\d', str(x.get('TICKER'))):
        return 'KR'
    return '?'

def holdings(code):
    t = get('https://navercomp.wisereport.co.kr/v2/ETF/index.aspx?cmp_cd=%s' % code)
    m = re.search(r'var CU_data = (\{.*?\});\s', t, re.S)
    return (json.loads(m.group(1)).get('grid_data') or []) if m else []

def us_master():
    rows = []
    for ex in ['nas', 'nys', 'ams']:
        z = zipfile.ZipFile(io.BytesIO(get('https://new.real.download.dws.co.kr/common/master/%smst.cod.zip' % ex, enc=None)))
        data = z.read(z.namelist()[0]).decode('cp949', errors='replace')
        for line in data.splitlines():
            f = line.split('\t')
            if len(f) < 13: continue
            try: price = float(f[12]) if f[12].strip() else None
            except ValueError: price = None
            rows.append(dict(exch=f[2], ticker=f[4], kor=f[6], eng=f[7], stype=f[8], price=price))
    return rows

def kr_master():
    """국내 상장 종목 이름 → 6자리 코드 (한투 종목 마스터)"""
    out = {}
    for fn, tail in [('kospi_code', 228), ('kosdaq_code', 222)]:
        z = zipfile.ZipFile(io.BytesIO(get('https://new.real.download.dws.co.kr/common/master/%s.mst.zip' % fn, enc=None)))
        data = z.read(z.namelist()[0]).decode('cp949', errors='replace')
        for line in data.split('\n'):
            s = line.rstrip('\r')
            if len(s) < tail + 22:
                continue
            code = s[0:9].strip()
            for cut in (tail - 1, tail):   # 줄바꿈 포함 여부에 따라 한 글자 차이
                nm = s[21:len(s) - cut].strip()
                if nm and nm not in out:
                    out[nm] = code
    return out

KR_EXCLUDE = re.compile(r'채권|국채|혼합|TDF|머니마켓|CD1년|CD금리|자산배분|멀티에셋|국제금|은행채|금리|TIF')

def is_equity_active(i):
    n = i['itemname']
    return '액티브' in n and i['etfTabCode'] in (1, 2, 4, 7) and not KR_EXCLUDE.search(n)

NON_US = re.compile(r'차이나|중국|홍콩|인도|일본|베트남|유럽|대만|China|India|Japan')

# 선생님이 콕 집어 넣은 ETF(2026-11-30 06:34 "이 셋도 넣어줘") — 미국 비중과 상관없이 넣고, 미국 종목만 쓴다
FORCE_US = {'0174B0': 'KoAct 글로벌AI메모리반도체액티브', '0132D0': 'KoAct 글로벌K컬처밸류체인액티브',
            '0219B0': 'KoAct 광통신&위성네트워크액티브'}

def us_related(name, us, cp, tab, code=''):
    """미국 주식과 연관된 액티브 ETF인가: 이름에 '미국'이 있거나, 자산 중 미국 비중 50% 이상(2026-11-30 선생님, 예전 40%),
    또는 FORCE_US. 국가 비중 자료가 없으면 해외 주식 탭이면서 다른 나라 이름이 없는 것."""
    if code in FORCE_US or '미국' in name:
        return True
    if cp:
        return (us or 0) >= 50
    return tab in (4, 7) and not NON_US.search(name)

def usdkrw():
    d = json.loads(get('https://m.stock.naver.com/front-api/marketIndex/productDetail?category=exchange&reutersCode=FX_USDKRW'))
    return float(d['result']['closePrice'].replace(',', ''))

# ---------- 종목명 → 티커 매칭 ----------
STOP = set('INC INCORPORATED CORP CORPORATION CO COMPANY LTD LIMITED PLC HOLDINGS HOLDING HLDGS GROUP GRP THE SA NV AG SE ADR ADS SPON SPONSORED ORD SHS SHARES COM COMMON STOCK USD NEW REIT LP LLC CLASS CL TR N V EACH REP REPR NPV PAR SER UNIT 1 W I NON VTG SHRS EQUITY REG NY SP GP'.split())
ABBR = {'INTL':'INTERNATIONAL','TECH':'TECHNOLOGIES','TECHNOLOGY':'TECHNOLOGIES','TECHNOLOGIE':'TECHNOLOGIES','SVCS':'SERVICES','SVC':'SERVICES','COS':'COMPANIES','MFG':'MANUFACTURING','PHARM':'PHARMACEUTICALS','PHARMA':'PHARMACEUTICALS','SYS':'SYSTEMS','SYSTEM':'SYSTEMS','SOFTWRE':'SOFTWARE','INDS':'INDUSTRIES','INDU':'INDUSTRIES','COMM':'COMMUNICATIONS','COMMUNICATION':'COMMUNICATIONS','FINL':'FINANCIAL','MGMT':'MANAGEMENT','SEMICONDUCTORS':'SEMICONDUCTOR','TRANSPRT':'TRANSPORT','INFO':'INFORMATION','LABS':'LABORATORIES','RES':'RESOURCES'}
DROP = {'HLDG','STORES','MOTORS','DE','NC','IN','VA','OHIO'}
ETFWORDS = ['ETF','FUND','TRUST','SPDR','ISHARES','VANGUARD','INVESCO','PROSHARES','DIREXION','GLOBAL X','JPMORGAN','JP MORGAN','NEOS','AMPLIFY','SCHWAB','FRANKLIN','ROUNDHILL','DEFIANCE','FIDELITY','JANUS','VANECK','SELECT SECTOR','WISDOMTREE','PREMIUM INCOME','DIR DLY','DIRX']
def toks(s):
    u = s.upper().replace('&', ' AND ').replace('.COM', ' COM')
    u = re.sub(r'\(([A-Z ]+)\)', r' \1 ', u); u = re.sub(r'USD\s*[0-9.]+', '', u)
    u = re.sub(r'(?:-|\s)CL(?:ASS)?\s*[A-C]\b', ' ', u); u = re.sub(r"'S\b", 'S', u)
    u = re.sub(r'\s*-\s*[A-C]\b', ' ', u); u = re.sub(r'\s[A-C]\s*$', ' ', u); u = re.sub(r'[^A-Z0-9 ]', ' ', u)
    return [ABBR.get(t, t) for t in u.split() if t not in STOP and t not in DROP]
def kind(name):
    u = name.upper()
    if '현금' in name or '예금' in name: return 'CASH'
    if re.search(r'\b(FUT|FUTURE|E-?MINI)\b', u) or 'FUT(' in u: return 'FUTURE'
    if re.search(r'\b(C|P)\d{3,6}\b', u) and 'INDEX' in u: return 'OPTION'
    if re.match(r'^T \d', u) or re.search(r'\b\d{1,2}/\d{2}/\d{2}\b', name): return 'BOND'
    if 'ETN' in u: return 'ETN'
    if re.search(r'[가-힣]', name): return 'KR_FUND'
    return 'ETF?' if any(w in u for w in ETFWORDS) else 'STOCK?'
def cls(s):
    m = re.search(r'(?:-|\s)CL(?:ASS)?\s*([A-C])\b', s.upper()); return m.group(1) if m else None
def tm(a, b): return a == b or (len(a) >= 3 and len(b) >= 3 and (a.startswith(b) or b.startswith(a)))
_IM = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'isin_map.json'), encoding='utf-8'))
ISIN_MAP, NO_PRICE = _IM['map'], set(_IM['noprice'])
LOCAL_ISIN = re.compile(r'^(JP|CN|HK|TW|DE|FR|IT|ES|SE|NO|DK|FI|AT|PT|AU|NZ|IN|BR|MX)[A-Z0-9]{9}\d$')


class Matcher:
    def __init__(self, master, overrides):
        self.m = master; self.mt = [toks(x['eng']) for x in master]; self.inv = collections.defaultdict(list)
        for i, tk in enumerate(self.mt):
            for t in set(tk[:2]): self.inv[t].append(i)
        self.tick = {x['ticker']: x for x in master}; self.over = overrides
    def best(self, name, etfpref):
        ht = toks(name)
        if not ht: return None, 0
        c = cls(name); bm = None; bs = -1
        for i in set(self.inv.get(ht[0], [])):
            x = self.m[i]; tk = self.mt[i]
            if not tk or not tm(ht[0], tk[0]): continue
            used = set(); hit = 0
            for h in ht:
                for j, t in enumerate(tk):
                    if j not in used and tm(h, t): used.add(j); hit += 1; break
            s = hit / len(ht) - 0.25 * (len(tk) - hit) / max(len(tk), 1)
            s += 0.05 if (x['stype'] == '3') == etfpref else 0
            if c and (x['kor'].strip().endswith(' ' + c)): s += 0.04
            s -= {'NYS': 0, 'NAS': 0.005, 'AMS': 0.01}.get(x['exch'], 0.02)
            if s > bs: bs, bm = s, x
        return bm, bs
    def match(self, name, ticker=None):
        if ticker in ISIN_MAP and name not in self.over:   # FunETF·거래소 표는 ISIN을 준다
            x = self.tick.get(ISIN_MAP[ticker])
            return (('ETF' if x['stype'] == '3' else 'STOCK'), x, 'isin') if x else ('NON_US', None, 'isin')
        if ticker and LOCAL_ISIN.match(ticker) and name not in self.over:   # 자국 상장 보통주가 이름이 비슷한 미국 종목으로 잘못 맞는 것 막기
            return 'NON_US', None, 'isin'
        if ticker and ticker in self.tick and name not in self.over:   # 운용사 PDF는 티커를 준다
            x = self.tick[ticker]
            return ('ETF' if x['stype'] == '3' else 'STOCK'), x, 'ticker'
        if name in self.over:
            t = self.over[name]
            if t is None: return 'NON_US', None, 'manual'
            x = self.tick.get(t)
            return ('ETF' if x and x['stype'] == '3' else 'STOCK'), x, 'manual'
        k = kind(name)
        if k in ('CASH', 'FUTURE', 'OPTION', 'BOND', 'ETN'): return k, None, '-'
        if k == 'KR_FUND': return 'KR_FUND', None, '-'
        x, s = self.best(name, k == 'ETF?')
        if x and s >= 0.75: conf = 'high'
        elif x and s >= 0.55 and len(toks(name)) >= 2 and len(toks(x['eng'])) >= 2 and tm(toks(name)[1], toks(x['eng'])[1]) \
                and not re.search(r'\b(CANADA|AUSTRALIA|JAPAN|OYJ|AB|AG|ASA|SPA|KK|BHD|TBK|PCL)\b', name.upper()): conf = 'mid'
        else: return 'UNMATCHED', None, None
        return ('ETF' if x['stype'] == '3' else 'STOCK'), x, conf

def krw(s):
    if not s: return None
    s = s.replace(',', '').replace(' ', ''); v = 0
    m = re.search(r'([\d.]+)조', s); v += float(m.group(1)) * 1e12 if m else 0
    m = re.search(r'([\d.]+)억', s); v += float(m.group(1)) * 1e8 if m else 0
    return v or None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--out', default='data'); ap.add_argument('--sleep', type=float, default=0.45)
    ap.add_argument('--date', default='', help='운용사 홈페이지에서 받을 보유 날짜(YYYY-MM-DD). 없으면 WiseReport만')
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    over = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'overrides.json'), encoding='utf-8'))
    items = etf_list(); byname = {i['itemname']: i for i in items}; bycode = {i['itemcode']: i for i in items}
    fx = usdkrw(); M = Matcher(us_master(), over)
    etfs = []
    for i in items:
        n = i['itemname']
        if not is_equity_active(i): continue
        d = analysis(i['itemcode']); time.sleep(a.sleep)
        ap_ = {x['detailTypeCode']: x['weight'] for x in (d.get('assetPortfolioList') or [])}
        cp = {x['detailTypeCode']: x['weight'] for x in (d.get('countryPortfolioList') or [])}
        eq = ap_.get('EQUITY') or 0; us = cp.get('US') or 0; kr = cp.get('KR') or 0
        region = ('국내' if kr >= 50 else '해외') if cp else ('국내' if i['etfTabCode'] in (1, 2) else '해외')
        if i['itemcode'] in FORCE_US:
            region = '해외'   # 미국 종목 티커를 맞추려고(국내 종목은 빠져도 됨 — 미국 주식만 씀)
        if not us_related(n, us, cp, i['etfTabCode'], i['itemcode']):   # 미국 상황 추적용: 미국 주식과 연관된 것만(2026-11-25)
            continue
        etfs.append(dict(code=i['itemcode'], name=n, d=d, eq=eq, us=us, kr=kr, region=region, tab=i['etfTabCode']))
    KRM = kr_master() if any(e['region'] == '국내' for e in etfs) else {}
    out_e, out_f, sec, unm = [], [], {}, collections.Counter()
    failed = []
    n_site = 0
    for e in etfs:
        g = site_grid(e['code'], a.date) if (a.date and e['region'] == '해외') else []
        if g:
            n_site += 1
        else:
            try:
                g = holdings(e['code'])
            except RuntimeError:
                failed.append(e['code']); continue   # 하루 빠진 ETF는 run_actions가 직전 보유를 이어 씀
        time.sleep(a.sleep)
        rows = []
        if e['region'] == '국내':
            for k_, x in enumerate(g):
                nm = x['STK_NM_KOR']; code = KRM.get(nm); it = byname.get(nm)
                kd = 'KR_ETF' if it else ('KR_STOCK' if code else ('CASH' if ('현금' in nm or '예금' in nm) else 'KR_OTHER'))
                tk = (it['itemcode'] if it else code)
                rows.append(dict(source_date=x['TRD_DT'], etf_code=e['code'], seq=k_ + 1, raw_name=nm, instrument=kd,
                                 ticker=tk, exchange='KRX' if tk else None, security_name_en=None, security_name_kr=nm,
                                 cu_qty=x['AGMT_STK_CNT'], price_usd=None, value_usd_per_cu=None, match_conf='name' if tk else None,
                                 weight_pct=x.get('ETF_WEIGHT')))
                if tk: sec[tk] = dict(ticker=tk, exchange='KRX', name_en='', name_kr=nm, instrument=kd, price_usd_master=None)
            g = []
        for k_, x in enumerate(g):
            nm = x['STK_NM_KOR']; kd, mx, conf = M.match(nm, x.get('TICKER')); price = None
            if kd in ('STOCK', 'ETF') and mx and mx['price']: price = mx['price']
            if kd == 'KR_FUND':
                it = byname.get(nm); kd = 'KR_ETF' if it else 'KR_OTHER'
                price = it['nowVal'] / fx if it else None
            if kd == 'UNMATCHED': unm[nm] += 1
            val = x['AGMT_STK_CNT'] * price if price else None
            rows.append(dict(source_date=x['TRD_DT'], etf_code=e['code'], seq=k_ + 1, raw_name=nm, instrument=kd,
                             ticker=mx['ticker'] if mx else None, exchange=mx['exch'] if mx else None,
                             security_name_en=mx['eng'] if mx else None, security_name_kr=mx['kor'] if mx else None,
                             cu_qty=x['AGMT_STK_CNT'], price_usd=round(price, 4) if price else None,
                             value_usd_per_cu=round(val, 2) if val else None, match_conf=conf, weight_pct=None))
            if mx: sec[mx['ticker']] = dict(ticker=mx['ticker'], exchange=mx['exch'], name_en=mx['eng'], name_kr=mx['kor'], instrument=kd, price_usd_master=mx['price'])
        tot = sum(r['value_usd_per_cu'] or 0 for r in rows); navps = bycode[e['code']]['nav'] / fx
        implied = tot / navps if navps else 0
        cu = next((c for c in [10000, 20000, 50000, 100000, 200000, 500000, 1000000, 2000000, 5000000] if c >= 0.95 * implied), None) if e['region'] == '해외' else None
        for r in rows:
            if g and g[0].get('SRC') == 'krx' and (g[r['seq'] - 1].get('ISIN') in NO_PRICE):
                continue   # 본토 주식 수에 ADR 가격을 곱하게 되는 종목 — 비중을 비워 둔다
            if r['value_usd_per_cu'] and g and g[0].get('CU_KRW'):   # 거래소 표: 1CU 설정현금액을 알아 좌수를 어림하지 않는다
                r['weight_pct'] = round(r['value_usd_per_cu'] * fx / g[0]['CU_KRW'] * 100, 3)
            elif r['value_usd_per_cu'] and cu: r['weight_pct'] = round(r['value_usd_per_cu'] / (navps * cu) * 100, 3)
        if g and g[0].get('SRC') in ('site', 'funetf', 'krx'):   # 운용사 PDF는 비중을 직접 준다 → 그 값을 쓴다(계산값보다 정확)
            for r, x in zip(rows, g):
                if x.get('ETF_WEIGHT') is not None: r['weight_pct'] = x['ETF_WEIGHT']
        ctry = {}
        if e['region'] == '해외' and g and g[0].get('SRC') in ('site', 'funetf', 'krx'):   # 원천(홈페이지 PDF) 전체 보유가 있을 때만 — WiseReport는 미국 밖 종목 이름만 줘서 나라를 못 앎
            for r, x in zip(rows, g):
                c = ctry_of(r, x)
                if c and r['weight_pct']:
                    ctry[c] = round(ctry.get(c, 0) + float(r['weight_pct']), 3)
        d = e['d']; n = e['name']
        etf_share = sum(r['weight_pct'] or 0 for r in rows if r['instrument'] in ('ETF', 'KR_ETF'))
        strat = '커버드콜·옵션' if any(k in n for k in ['커버드콜', '버퍼', '목표헤지', '프리미엄']) else ('재간접(ETF 편입)' if etf_share > 50 else '주식')
        house = (d.get('issuerName') or '').replace('(ETF)', '').strip()
        house = {'한국투신운용': '한국투자신탁운용', '삼성액티브자산': '삼성액티브자산운용'}.get(house, house)
        out_e.append(dict(etf_code=e['code'], etf_name=n, brand=n.split()[0], house=house,
                          listed_date=d.get('listedDate') and '%s-%s-%s' % (d['listedDate'][:4], d['listedDate'][4:6], d['listedDate'][6:]),
                          base_index=d.get('etfBaseIndex'), total_fee_pct=d.get('totalFee'), total_nav_krw=krw(d.get('totalNav')),
                          scope=e['region'], region=e['region'], strategy=strat,
                          naver_us_weight_pct=e['us'], naver_equity_weight_pct=e['eq'], holdings_count=len(rows),
                          us_stock_weight_pct=round(sum(r['weight_pct'] or 0 for r in rows if r['instrument'] in ('STOCK', 'KR_STOCK')), 1),
                          nav_per_share_krw=bycode[e['code']]['nav'], cu_size_est=cu, fx_usdkrw=fx,
                          source_date=rows[0]['source_date'] if rows else None,
                          holdings_src=((g and g[0].get('SRC')) or 'wisereport'),
                          ctry_json=json.dumps(ctry, ensure_ascii=False, sort_keys=True) if ctry else ''))
        out_f += rows
    day = max((r['source_date'] for r in out_f if r['source_date']), default=time.strftime('%Y-%m-%d'))   # ETF마다 날짜가 다를 수 있음(홈페이지 그날 / WiseReport 하루 전)
    def w(fn, rs):
        if not rs: return
        with open(os.path.join(a.out, fn), 'w', newline='', encoding='utf-8') as f:
            wr = csv.DictWriter(f, fieldnames=list(rs[0].keys())); wr.writeheader(); wr.writerows(rs)
    w('dim_etf_%s.csv' % day, out_e); w('fact_pdf_daily_%s.csv' % day, out_f)
    w('dim_security_%s.csv' % day, sorted(sec.values(), key=lambda x: x['ticker']))
    w('unmatched_names_%s.csv' % day, [dict(raw_name=k, n_rows=v) for k, v in unm.most_common()])
    with open(os.path.join(a.out, 'failed_codes.txt'), 'w') as fh:
        fh.write('\n'.join(failed))
    print('ETF', len(out_e), '보유 행', len(out_f), '미매칭', len(unm), '못 받은 ETF', len(failed), '기준일', day,
          '/ 운용사 홈페이지', n_site, '· WiseReport', len(out_e) - n_site, collections.Counter(e['source_date'] for e in out_e).most_common())

if __name__ == '__main__':
    main()
