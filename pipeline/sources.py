"""운용사 홈페이지에서 '그날의 보유종목(PDF)'을 받아 같은 모양으로 맞춘다.

돌려주는 값: (기준일 또는 None, 행 목록)
  행 = {'k': 종목키, 'n': 이름, 'i': ISIN 또는 '', 'q': CU당 수량, 'v': 평가금액(원), 'w': 비중(%)}
  종목키: 미국 주식은 티커(NVDA), 나머지는 사이트가 준 코드 그대로(ISIN, '005930 KS', 'NQH4 INDEX' 등)
  기준일: 사이트가 응답에 날짜를 적어 주면 'YYYYMMDD', 안 적어 주면 None
설정현금액(CASH00000001)은 보유종목이 아니라서 뺀다.
"""
import io
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

UA = {'User-Agent': 'Mozilla/5.0 (personal research; daily once)'}


class Throttled(Exception):
    pass


def http(url, data=None, headers=None, timeout=40):
    h = dict(UA)
    if headers:
        h.update(headers)
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    req = urllib.request.Request(url, data=body, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise Throttled(url)
        raise


def fnum(x):
    if x is None:
        return None
    s = str(x).replace(',', '').replace('%', '').strip()
    if s in ('', '-'):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def tkey(code):
    """'NVDA US EQUITY' / 'NVDA US Equity' / 'NVDA US' / 'NVDA UW' → 'NVDA'"""
    c = re.sub(r'\s+', ' ', str(code or '').strip())
    m = re.match(r'^([A-Z0-9.\-/]+) (US|UW|UN|UQ|UA|UR|UP|UV)( EQUITY)?$', c, re.I)
    if m:
        return m.group(1).upper().replace('/', '.')
    return c


class _Cells(HTMLParser):
    """<tr> 마다 <td>/<th> 글자를 모은다."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell, self.attrs = [], None, None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self.row, self.attrs = [], dict(attrs)
        elif tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.row is not None and self.cell is not None:
            self.row.append(re.sub(r'\s+', ' ', ''.join(self.cell)).strip())
            self.cell = None
        elif tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, d):
        if self.cell is not None:
            self.cell.append(d)


def cells(html):
    p = _Cells()
    p.feed(html)
    return p.rows


def row(k, n='', i='', q=None, v=None, w=None):
    return {'k': k, 'n': (n or '').strip(), 'i': i or '', 'q': q, 'v': v, 'w': w}


# ── 타임폴리오 TIME ────────────────────────────────────────────
def time_pdf(idx, d):
    html = http('https://timeetf.co.kr/m11_view.php?idx=%s&cate=&pdfDate=%s-%s-%s' % (idx, d[:4], d[4:6], d[6:])).decode('utf-8', 'replace')
    m = re.search(r'name="pdfDate"[^>]*value="(\d{4})-(\d{2})-(\d{2})"', html) or re.search(r'value="(\d{4})-(\d{2})-(\d{2})"[^>]*name="pdfDate"', html)
    # 표 찾기: '종목코드 … 비중' 머리줄 다음 줄들
    out, on = [], False
    for r in cells(html):
        if not on:
            if r and r[0].startswith('종목코드') and any('비중' in c for c in r):
                on = True
            continue
        if len(r) < 5:
            if out:
                break
            continue
        out.append(row(tkey(r[0]), r[1], '', fnum(r[2]), fnum(r[3]), fnum(r[4])))
    echo = ''.join(m.groups()) if m else None
    return (echo if echo == d else None), out


# ── 한국투자 ACE ───────────────────────────────────────────────
def ace_pdf(fund, d):
    j = json.loads(http('https://papi.aceetf.co.kr/api/funds/%s/pdf?page=1&size=1000&std_dt=%s' % (fund, d)))
    out, echo = [], None
    for x in j.get('pdfList') or []:
        echo = (x.get('std_DT') or '').replace('-', '') or echo
        out.append(row(tkey(x.get('jm_KSC_CD')), x.get('sec_NM'), '', fnum(x.get('cu_ITEM_CNT')), fnum(x.get('val_AM')), fnum(x.get('wg'))))
    return echo, out


# ── 삼성 KODEX / 삼성액티브 KoAct (같은 엑셀 형식) ─────────────
def _samsung_xls(url, d):
    import xlrd
    b = http(url)
    if not b or b[:4] != b'\xd0\xcf\x11\xe0':   # 엑셀이 아니면 자료 없음
        return None, []
    s = xlrd.open_workbook(file_contents=b).sheet_by_index(0)
    echo, head, out = None, None, []
    for i in range(s.nrows):
        vals = [str(c.value).strip() for c in s.row(i)]
        if echo is None and re.match(r'^\d{4}[/.-]\d{2}[/.-]\d{2}$', vals[0]):
            echo = re.sub(r'\D', '', vals[0])
            continue
        if head is None:
            if '종목명' in vals and any('비중' in v for v in vals):
                head = {v: j for j, v in enumerate(vals)}
            continue
        g = lambda name: vals[head[name]] if name in head and head[name] < len(vals) else ''
        wcol = next((v for v in head if '비중' in v), None)
        isin_ = g('ISIN')
        code = g('종목코드') or isin_
        if not code or code == 'CASH00000001':
            continue
        w = fnum(vals[head[wcol]]) if wcol else None
        if w is not None:
            w *= 100   # 엑셀은 0.0797 처럼 비율로 준다
        vcol = next((v for v in head if '평가금액' in v), None)
        out.append(row(tkey(code), g('종목명'), isin_, fnum(g('수량')), fnum(vals[head[vcol]]) if vcol else None, w))
    return echo, out


def kodex_pdf(fid, d):
    return _samsung_xls('https://m.samsungfund.com/excel_pdf.do?fId=%s&gijunYMD=%s' % (fid, d), d)


def koact_pdf(fid, d):
    return _samsung_xls('https://www.samsungactive.co.kr/excel_pdf.do?fId=%s&gijunYMD=%s' % (fid, d), d)


# ── 미래에셋 TIGER ─────────────────────────────────────────────
def tiger_pdf(isin_, d):
    html = http('https://investments.miraeasset.com/tigeretf/ko/product/search/detail/pdfListAjax.ajax',
                {'ksdFund': isin_, 'pageIndex': '1', 'firstIndex': '0', 'listCnt': '500',
                 'fixDate': '%s.%s.%s' % (d[:4], d[4:6], d[6:]), 'prfPrd': 'Week01', 'order': 'SRD'},
                {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'}).decode('utf-8', 'replace')
    out = []
    for r in cells(html):
        if len(r) >= 5 and r[0]:
            out.append(row(tkey(r[0]), r[1], '', fnum(r[2]), fnum(r[3]), fnum(r[4])))
    return None, out


# ── KB RISE ────────────────────────────────────────────────────
# 12/10 O-etf-빈4곳: 서버에서 kbam.co.kr가 시간 초과로 12/5부터 0176E0·495940이 날마다 WiseReport로 넘어감 →
# 같은 KB 자료를 다른 호스트(riseetf.co.kr)에서도 한 번 시도한다. 순서·호스트는 RISE_HOSTS(쉼표)로 바꿀 수 있다.
# 어느 호스트도 JSON 보유를 주지 않으면 마지막 오류를 그대로 올려 예전처럼(집 컴퓨터 파일 → WiseReport) 넘어간다.
RISE_HOSTS = [h for h in (os.environ.get('RISE_HOSTS') or 'https://kbam.co.kr,https://www.riseetf.co.kr').split(',') if h]


def rise_pdf(fund, d):
    j, last = None, None
    for host in RISE_HOSTS:
        try:
            raw = http('%s/api/products/etfs/%s/holdings?base_dt=%s' % (host.rstrip('/'), fund, d), timeout=20)
            x = json.loads(raw)
            if not isinstance(x, dict) or 'items' not in x:
                raise ValueError('보유 형식 아님(%s)' % host.split('//')[-1])
            j = x
            break
        except Throttled:
            raise
        except Exception as e:
            last = e
    if j is None:
        raise last or RuntimeError('RISE 호스트 없음')
    out = []
    for x in j.get('items') or []:
        c = x.get('item_cd') or ''
        if c == 'CASH00000001':
            continue
        out.append(row(c, x.get('item_nm'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('shares')), fnum(x.get('vamt')), fnum(x.get('ratio'))))
    return (j.get('base_dt') or None), out


# ── 키움 KIWOOM ────────────────────────────────────────────────
_BR = {}


def _browser_post(page_url, url, form):
    """보통 크롬으로 page_url을 열고 그 안에서 POST — 키움 사이트는 중간 인증서를 빠뜨려 파이썬은 열지 못하지만(검증 실패)
    크롬은 AIA로 중간 인증서를 받아 정상 검증한다(서버 시험 12/2 21:36 O-etf-4). 검증을 끄지 않는다. 크롬은 한 번만 띄운다."""
    if 'page' not in _BR:
        import atexit
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        b = pw.chromium.launch()
        _BR.update(pw=pw, b=b, page=b.new_page(locale='ko-KR'))

        def _close():
            try:
                _BR['b'].close()
                _BR['pw'].stop()
            except Exception:
                pass
        atexit.register(_close)
    pg = _BR['page']
    if not pg.url.startswith(page_url):
        pg.goto(page_url, timeout=40000, wait_until='domcontentloaded')
    txt = pg.evaluate("""async ([u, f]) => { const r = await fetch(u, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'}, body: new URLSearchParams(f).toString()}); if (!r.ok) throw new Error('HTTP ' + r.status); return await r.text(); }""", [url, form])
    return txt.encode('utf-8')


def kiwoom_pdf(code, d):
    url = 'https://www.kiwoometf.com/service/etf/KO02010200MAjax4'
    form = {'schGubun1': code, 'startDate': d}
    try:
        raw = http(url, form, {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'})
    except urllib.error.URLError as e:
        if 'CERTIFICATE_VERIFY_FAILED' not in str(getattr(e, 'reason', e)):
            raise
        raw = _browser_post('https://www.kiwoometf.com/', url, form)
    j = json.loads(raw)
    out, echo = [], None
    for x in j.get('pdfList') or []:
        echo = re.sub(r'\D', '', x.get('businessDate') or '') or echo
        c = x.get('gcode') or x.get('itemCode') or ''
        if c == 'CASH00000001':
            continue
        out.append(row(c, x.get('itemTitle'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('volume')), fnum(x.get('assessment')), fnum(x.get('ratio'))))
    return echo, out

# ── 신한 SOL ───────────────────────────────────────────────────
SOL_FUND = {'0118S0': '211099', '494210': '211064'}   # 상장코드 → 신한 펀드코드(없으면 검색 API로 채움)


def sol_fund(code):
    if code not in SOL_FUND:
        j = json.loads(http('https://www.soletf.com/api/etf/pds/search?keyword=' + urllib.parse.quote('액티브')))
        for x in j.get('items') or []:
            if x.get('ETF_CD6') and x.get('FUND_CD'):
                SOL_FUND[x['ETF_CD6']] = x['FUND_CD']
    return SOL_FUND.get(code)


def sol_pdf(code, d):
    """code: 상장코드(0118S0). 응답 WORK_DT가 그날이 아니면 그날 자료 없음."""
    fund = sol_fund(code)
    if not fund:
        return None, []
    j = json.loads(http('https://www.soletf.com/api/fund/pdfList?fund_cd=%s&work_dt=%s' % (fund, d)))
    out, echo = [], None
    for x in j or []:
        echo = x.get('WORK_DT') or echo
        c = x.get('STOCK_CODE') or ''
        if c == 'CASH00000001':
            continue
        out.append(row(c, x.get('SEC_NM'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('QTY')), fnum(x.get('PRICE')), fnum(x.get('WT_DISP'))))
    return echo, out


# ── NH-Amundi HANARO ──────────────────────────────────────────
def _shift(d, n):
    import datetime as dt
    return (dt.date(int(d[:4]), int(d[4:6]), int(d[6:])) + dt.timedelta(days=n)).strftime('%Y%m%d')


def hanaro_pdf(uid, d):
    """uid: 하나로 펀드 페이지 번호(/fund/<uid>). 보유 목록은 날짜가 없으면 가장 최근 날을 주므로 페이지의 maxBaseDate로 날짜를 확인한다.

    홈페이지 기준일은 거래소 PDF 날짜의 하루 앞(달력일)이다. 12/28에 거래소 표와 한 번 대조: 홈페이지 12/21·12/22·12/23·12/27의 수량과
    원화현금이 거래소 12/22·12/23·12/24·12/28과 원 단위까지 같았다. 그래서 +1일 한 날짜(다른 집과 같은 거래일)로 돌려준다."""
    page = http('https://www.hanaroetf.com/fund/%s' % uid).decode('utf-8', 'replace')
    m = re.search(r'data-target="maxBaseDate"\s+value="(\d{4})\.(\d{2})\.(\d{2})"', page)
    echo = _shift(''.join(m.groups()), 1) if m else None
    if not echo:
        return None, []
    # 12/10 O-etf-빈4곳: 20:10에 사이트 기준일이 아직 전날이면 예전엔 빈 목록 → WiseReport(하루 늦음)로 넘어가 원천이 날마다 바뀌었다.
    # 이제 사이트의 가장 최근 기준일(echo) 보유를 그대로 받아 echo와 함께 돌려준다. 받을지(하루 앞까지만)는 collect_active_etf.site_grid가 정한다.
    b = echo if echo < d else d
    q = _shift(b, -1)
    html = http('https://www.hanaroetf.com/api/v1/fund/%s/get-fund-holdings-list?baseDate=%s.%s.%s' % (uid, q[:4], q[4:6], q[6:])).decode('utf-8', 'replace')
    out = []
    for r in cells(html):
        if len(r) < 6 or not r[1] or r[1] == 'CASH00000001':
            continue
        c = r[1]
        out.append(row(c, r[2], c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(r[3]), fnum(r[4]), fnum(r[5])))
    return b, out


# ── 에셋플러스 ─────────────────────────────────────────────────
def assetplus_pdf(name, d):
    """name: /data/etf/ETF_PDF_<name>.txt (그날 하나만 줌 — F12506이 기준일). 미국 주식은 RIC(SHOP.O)에서 티커."""
    j = json.loads(http('https://www.assetplus.co.kr/data/etf/ETF_PDF_%s.txt' % name).decode('utf-8', 'replace'))
    out, echo = [], None
    for x in j.get('results') or []:
        echo = x.get('F12506') or echo
        isin_ = x.get('F16316') or ''
        if isin_ == 'CASH00000001':
            continue
        ric = x.get('F16006') or ''
        mm = re.match(r'^([A-Z][A-Z0-9.\-]*?)\.(O|OQ|N|A|P|K)$', ric)
        k = mm.group(1) if mm else isin_
        w = fnum(x.get('F34743'))
        out.append(row(k, x.get('ENG_NAME') or x.get('F16004'), isin_ if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', isin_) else '', fnum(x.get('F16499')), fnum(x.get('F16588')), (w / 100.0) if w is not None else None))
    return echo, out


# ── 한화 PLUS ──────────────────────────────────────────────────
def plus_pdf(n, d):
    """n: PLUS 상품 번호(/product/detail?n=006397). 날짜가 없으면 가장 최근 날을 주므로 wkdate로 확인한다(서버 시험 12/2 21:23)."""
    j = json.loads(http('https://www.plusetf.co.kr/api/v1/product/pdf/list?n=%s&d=%s&page=0&pageSize=1000' % (n, d)))
    out, echo = [], None
    for x in j.get('content') or []:
        echo = x.get('wkdate') or echo
        c = x.get('jmCd') or x.get('krJmCd') or ''
        if not c or c == 'CASH00000001':
            continue
        out.append(row(tkey(c), x.get('jmNm'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('amount')), None, fnum(x.get('ratio'))))
    return echo, out


# ── DB 마이티 ──────────────────────────────────────────────────
def _xlsx_rows(b):
    """표준 라이브러리로 xlsx 첫 시트를 [[값…]…]로(서버 venv에 openpyxl이 없음). 날짜는 엑셀 일련번호 그대로."""
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    z = zipfile.ZipFile(io.BytesIO(b))
    ss = []
    if 'xl/sharedStrings.xml' in z.namelist():
        for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si', ns):
            ss.append(''.join(t.text or '' for t in si.iter('{%s}t' % ns['m'])))
    sheet = sorted(n for n in z.namelist() if n.startswith('xl/worksheets/sheet'))[0]
    rows = []
    for r in ET.fromstring(z.read(sheet)).iter('{%s}row' % ns['m']):
        vals = {}
        for c in r.findall('m:c', ns):
            ref = re.match(r'([A-Z]+)', c.get('r', 'A')).group(1)
            col = 0
            for ch in ref:
                col = col * 26 + ord(ch) - 64
            v = c.find('m:v', ns)
            t = c.get('t')
            if t == 's' and v is not None:
                val = ss[int(v.text)]
            elif t == 'inlineStr':
                val = ''.join(x.text or '' for x in c.iter('{%s}t' % ns['m']))
            else:
                val = v.text if v is not None else None
            vals[col - 1] = val
        rows.append([vals.get(i) for i in range(max(vals) + 1)] if vals else [])
    return rows


def mighty_pdf(fund, d):
    """fund: DB자산운용 펀드 페이지 번호(db-asset.com/front/kr/fund/42100). 페이지의 'PDF' 내려받기(xlsx, 날마다 번호가 바뀜)를 받는다.
    비중 칸이 없어 평가금액 합(설정현금액 줄 빼고)으로 나눠 비중을 만든다."""
    import datetime as _dt
    page = http('https://db-asset.com/front/kr/fund/%s' % fund).decode('utf-8', 'replace')
    m = re.search(r'href="(/fund/download/\d+)">\s*PDF\s*<', page)
    if not m:
        return None, []
    b = http('https://db-asset.com' + m.group(1))
    if b[:2] != b'PK':
        return None, []
    rows = _xlsx_rows(b)
    head = next((i for i, r in enumerate(rows) if r and '종목코드' in [str(x) for x in r] and '수량' in [str(x) for x in r]), None)
    if head is None:
        return None, []
    H = {str(v): j for j, v in enumerate(rows[head]) if v}
    echo, raw = None, []
    for r in rows[head + 1:]:
        g = lambda k: r[H[k]] if H.get(k) is not None and H[k] < len(r) else None
        c, nm = g('종목코드'), g('종목')
        if not c and not nm:
            continue
        dd = g('공시일자')
        if dd and echo is None:
            try:
                echo = (_dt.date(1899, 12, 30) + _dt.timedelta(days=int(float(dd)))).strftime('%Y%m%d')
            except ValueError:
                echo = re.sub(r'\D', '', str(dd))[:8] or None
        raw.append((c or '', nm, fnum(g('수량')), fnum(g('평가금액(원)'))))
    tot = sum(v or 0 for c, _n, _q, v in raw if c != 'CASH00000001') or None   # 설정현금액(CASH00000001)은 바구니 전체 값이라 빼고 더함
    out = []
    for c, nm, q, v in raw:
        if c == 'CASH00000001':
            continue
        out.append(row(c, nm, c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', q, v, round(v / tot * 100, 4) if (v and tot) else None))
    return echo, out


FETCH = {'TIME': time_pdf, 'ACE': ace_pdf, 'KODEX': kodex_pdf, 'KoAct': koact_pdf,
         'TIGER': tiger_pdf, 'RISE': rise_pdf, 'KIWOOM': kiwoom_pdf,
         'SOL': sol_pdf, 'HANARO': hanaro_pdf, '에셋플러스': assetplus_pdf, 'PLUS': plus_pdf, '마이티': mighty_pdf}


# ── FunETF — 모든 집의 다음 길(비중까지 줌) ─────────────────────────
def funetf_pdf(isin_, d):
    """공개 JSON, 로그인 없음. 서울 서버에서만 닿는다(해외 IP는 403). 날짜는 거래소와 같다. 반환 행 목록, 표가 아직 없으면 []."""
    j = json.loads(http('https://www.funetf.co.kr/api/public/product/view/etfpdf?itemId=%s&etfPdfYmd=%s' % (isin_, d),
                        headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'}, timeout=25).decode('utf-8', 'replace') or '[]')
    arr = j if isinstance(j, list) else (j.get('data') or [])
    out = []
    for x in arr:
        c = str(x.get('grpItmNo') or x.get('ticker') or '').strip()
        if not c or c.startswith('CASH'):
            continue
        n = str(x.get('citmNm') or x.get('ticker') or c)
        segs = [s.strip() for s in n.split('/') if re.search('[A-Za-z]', s) and not re.search('[가-힣]', s)]   # '엔비디아/NVIDIA Corp' → 영문
        n = n if not re.search('[가-힣]', n) else (max(segs, key=len) if segs else n)
        out.append(row(c, n, c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('icuStkc')), fnum(x.get('evAmt')), fnum(x.get('evP'))))
    return out


# ── ETFro(KG제로인) — FunETF 다음 길 ──────────────────────────────
ETFRO_EX = {'홍콩': 'HK', '도쿄': 'JP', '선전': 'C2', '상하이': 'C1', '프랑스': 'FP', '영국': 'LN', '독일': 'GY', '스위스': 'SW', '호주': 'AU',
            '싱가포르': 'SP', '이탈리아': 'IM', '스웨덴': 'SS', '네덜란드': 'NA', '스페인': 'SM', '대만': 'TT', '캐나다': 'CN'}


def etfro_pdf(code, d):
    """공개 JSON, 로그인 없음. robots.txt가 수집을 환영하고 출처 표기를 부탁한다(12/28 확인). 국내 ETF 모두, 가장 최근 거래일 표만 준다.

    12/28 대조: 앞서 채운 셋(HANARO 2, SKY 1)의 미국 종목 수량이 모두 같음. 기준일이 d가 아니면 빈 목록. 현금 줄은 없다.
    비중은 그쪽 값이 현금을 뺀 것이라 쓰지 않고, 평가금액 ÷ (NAV × 설정단위)로 계산한다. 미국 밖 상장은 'code 나라' 꼴로 돌려준다."""
    j = json.loads(http('https://etfro.com/etf/%s.json' % code, headers={'User-Agent': 'seoks-etf/1', 'Accept': 'application/json'}, timeout=25).decode('utf-8', 'replace'))
    h, q = j.get('holdings') or {}, j.get('quote') or {}
    if str(h.get('as_of') or '') != d:
        return []
    cu = (fnum(q.get('nav')) or 0) * (fnum(q.get('cu_unit')) or 0)
    out = []
    for x in h.get('items') or []:
        c, m = str(x.get('code') or '').strip(), str(x.get('market') or '')
        isin_ = c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else ''
        ex = next((v for k, v in ETFRO_EX.items() if k in m), None)
        v = fnum(x.get('evaluation_price'))
        k = isin_ or (c + ' ' + ex if ex else c.replace('.', '/') if '해외' in m else c)      # 미국 종목 마스터는 BRK/B로 적는다
        out.append(row(k, x.get('name') or c, isin_, fnum(x.get('unit1_cu_stocks')), v, round(v / cu * 100, 3) if v and cu else None))
    return out


def fetch(house, param, d, retries=4):
    """예외는 다시 시도하고, 끝내 안 되면 RuntimeError (자료 없음과 구분)."""
    last = None
    for i in range(retries):
        try:
            return FETCH[house](param, d)
        except Throttled:
            time.sleep(60 * (i + 1))
            last = 'throttled'
        except Exception as e:   # 네트워크·형식 오류 — 까닭을 짧게 남김(12/2 O-etf-3: 서버에서 RISE·KIWOOM URLError)
            last = (type(e).__name__ + ' ' + str(getattr(e, 'reason', '') or e))[:90]
            time.sleep(min(60, 4 * 2 ** i))
    raise RuntimeError(last or 'fail')
