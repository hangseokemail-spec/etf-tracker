"""운용사 홈페이지에서 '그날의 보유종목(PDF)'을 받아 같은 모양으로 맞춘다.

돌려주는 값: (기준일 또는 None, 행 목록)
  행 = {'k': 종목키, 'n': 이름, 'i': ISIN 또는 '', 'q': CU당 수량, 'v': 평가금액(원), 'w': 비중(%)}
  종목키: 미국 주식은 티커(NVDA), 나머지는 사이트가 준 코드 그대로(ISIN, '005930 KS', 'NQH4 INDEX' 등)
  기준일: 사이트가 응답에 날짜를 적어 주면 'YYYYMMDD', 안 적어 주면 None
설정현금액(CASH00000001)은 보유종목이 아니라서 뺀다.
"""
import io
import json
import re
import time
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
def rise_pdf(fund, d):
    j = json.loads(http('https://kbam.co.kr/api/products/etfs/%s/holdings?base_dt=%s' % (fund, d)))
    out = []
    for x in j.get('items') or []:
        c = x.get('item_cd') or ''
        if c == 'CASH00000001':
            continue
        out.append(row(c, x.get('item_nm'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('shares')), fnum(x.get('vamt')), fnum(x.get('ratio'))))
    return (j.get('base_dt') or None), out


# ── 키움 KIWOOM ────────────────────────────────────────────────
def kiwoom_pdf(code, d):
    j = json.loads(http('https://www.kiwoometf.com/service/etf/KO02010200MAjax4', {'schGubun1': code, 'startDate': d},
                        {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'}))
    out, echo = [], None
    for x in j.get('pdfList') or []:
        echo = re.sub(r'\D', '', x.get('businessDate') or '') or echo
        c = x.get('gcode') or x.get('itemCode') or ''
        if c == 'CASH00000001':
            continue
        out.append(row(c, x.get('itemTitle'), c if re.match(r'^[A-Z]{2}[A-Z0-9]{9}\d$', c) else '', fnum(x.get('volume')), fnum(x.get('assessment')), fnum(x.get('ratio'))))
    return echo, out


FETCH = {'TIME': time_pdf, 'ACE': ace_pdf, 'KODEX': kodex_pdf, 'KoAct': koact_pdf,
         'TIGER': tiger_pdf, 'RISE': rise_pdf, 'KIWOOM': kiwoom_pdf}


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
