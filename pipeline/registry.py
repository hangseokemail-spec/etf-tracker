"""ETF 코드 → 운용사·자료 출처(운용사 홈페이지) 대응표.

src 가 None 인 ETF 는 운용사 사이트에 날짜별 보유종목이 없어서(또는 아직 못 찾아서)
과거 자료를 못 받고, 매일 수집(네이버·와이즈리포트)으로만 쌓는다.
"""

HOUSE_OF_PREFIX = {
    'TIME': 'TIME', 'KODEX': 'KODEX', 'ACE': 'ACE', 'KoAct': 'KoAct', 'TIGER': 'TIGER',
    '1Q': '1Q', 'PLUS': 'PLUS', 'RISE': 'RISE', 'HANARO': 'HANARO', 'SOL': 'SOL',
    '에셋플러스': '에셋플러스', 'KIWOOM': 'KIWOOM', '마이티': '마이티',
}

# 타임폴리오: timeetf.co.kr/m11_view.php?idx=
TIME = {'426030': 2, '426020': 5, '456600': 6, '494180': 8, '485810': 9, '0019K0': 10,
        '478150': 20, '0113D0': 22}

# 한국투자 ACE: papi.aceetf.co.kr/api/funds/{펀드코드}/pdf
ACE = {'414270': 'K55101DP1319', '438080': 'K55101DU8887', '438100': 'K55101DU8879',
       '457480': 'K55101E19387', '483320': 'K55101EB6172', '483330': 'K55101EB6081',
       '483340': 'K55101EB6099', '0049M0': 'K55101EK7344', '0118Z0': 'K55101EO4453',
       '0127M0': 'K55101EP9626', '0127P0': 'K55101EP9634', '0180V0': 'K55101ET7451'}

# 삼성 KODEX: m.samsungfund.com/excel_pdf.do?fId=
KODEX = {'411420': '2ETFF9', '441640': '2ETFH4', '475080': '2ETFM1', '0026E0': '2ETFP8',
         '0028X0': '2ETFQ6', '0041E0': '2ETFQ9', '0068M0': '2ETFR7', '0144L0': '2ETFT4',
         '0241D0': '2ETFW4', '0254S0': '2ETFW7'}

# 삼성액티브 KoAct: www.samsungactive.co.kr/excel_pdf.do?fId=
KOACT = {'0015B0': '2ETFQ1', '471040': '2ETFL3', '0104H0': '2ETFS3', '0020H0': '2ETFQ5',
         '497780': '2ETFO9', '0186L0': '2ETFU7', '0093D0': '2ETFR9', '0051A0': '2ETFR2',
         '0113G0': '2ETFS9', '490330': '2ETFO5'}

# 미래에셋 TIGER: ISIN 으로 조회
TIGER = ['466950', '491010', '0060H0', '412770', '387270', '0223R0', '0015K0']

# KB RISE: kbam.co.kr/api/products/etfs/{fund_cd}/holdings
RISE = {'0176E0': '44K3', '495940': '44H6', '459750': '44E7'}

# 키움 KIWOOM: kiwoometf.com KO02010200MAjax4
KIWOOM = ['459790', '0084E0', '0015F0', '0084D0', '0015E0']

# 신한 SOL: soletf.com /api/fund/pdfList?fund_cd=&work_dt= (펀드코드는 sources.SOL_FUND, 모르면 검색 API) — 12/2 O-etf-4
SOL = ['0118S0', '494210']

# NH-Amundi HANARO: hanaroetf.com /fund/<uid> 페이지 maxBaseDate + /api/v1/fund/<uid>/get-fund-holdings-list?baseDate=
HANARO = {'461340': '63DB8E39AFF3482D', '0219Z0': '3DF9E0B3B0C74485'}

# 에셋플러스: assetplus.co.kr /data/etf/ETF_PDF_<이름>.txt (그날 하나만, F12506 기준일)
ASSETPLUS = {'407830': 'global', '433220': 'Black_global', '462340': 'Senior_global', '477490': 'GLOBALFOCUS10',
             '451150': 'Young_global'}

# 한화 PLUS: plusetf.co.kr /api/v1/product/pdf/list?n=<상품 번호>&d= (wkdate로 날짜 확인)
PLUS = {'0153X0': '006397', '0166T0': '006398', '0270V0': '006411'}

# DB 마이티: db-asset.com /front/kr/fund/<번호> 페이지의 'PDF' 내려받기(xlsx)
MIGHTY = {'0236J0': '42100'}

# 유리 SKY(0278L0 미국코어반도체액티브, 12/22 상장): yurieasset.co.kr /yurie/detail.asp?fund_nkind=1&FUND=60616
# 12/24 서버에서 확인 — 기준가·자산 합계·투자설명서만 있고 날짜별 보유종목(PDF)은 없다(같은 회사 SKY200도 같음). 그래서 대응표에 안 넣고 WiseReport로 쌓는다.

# 집별 예의 있는 간격(초) — 한 집 사이트에 1초 넘게 쉬며 한 건씩
GAP = {'TIME': 1.0, 'ACE': 1.0, 'KODEX': 2.5, 'KoAct': 2.5, 'TIGER': 1.2, 'RISE': 1.0, 'KIWOOM': 1.2,
       'SOL': 1.2, 'HANARO': 1.2, '에셋플러스': 1.2, 'PLUS': 1.2, '마이티': 1.2}


def isin(code):
    body = 'KR7' + code + '00'
    digits = ''.join(str(int(c, 36)) for c in body)
    s = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        s += d
    return body + str((10 - s % 10) % 10)


def source_of(code):
    """(집, 매개값) — 날짜별 보유종목을 줄 수 있는 곳이 없으면 (None, None)."""
    if code in TIME:
        return 'TIME', TIME[code]
    if code in ACE:
        return 'ACE', ACE[code]
    if code in KODEX:
        return 'KODEX', KODEX[code]
    if code in KOACT:
        return 'KoAct', KOACT[code]
    if code in TIGER:
        return 'TIGER', isin(code)
    if code in RISE:
        return 'RISE', RISE[code]
    if code in KIWOOM:
        return 'KIWOOM', code
    if code in SOL:
        return 'SOL', code
    if code in HANARO:
        return 'HANARO', HANARO[code]
    if code in ASSETPLUS:
        return '에셋플러스', ASSETPLUS[code]
    if code in PLUS:
        return 'PLUS', PLUS[code]
    if code in MIGHTY:
        return '마이티', MIGHTY[code]
    return None, None


def codes_of(house):
    table = {'TIME': TIME, 'ACE': ACE, 'KODEX': KODEX, 'KoAct': KOACT, 'RISE': RISE, 'HANARO': HANARO, '에셋플러스': ASSETPLUS, 'PLUS': PLUS, '마이티': MIGHTY}
    if house in table:
        return list(table[house])
    return {'TIGER': TIGER, 'KIWOOM': KIWOOM, 'SOL': SOL}.get(house, [])


HOUSES = ['TIME', 'ACE', 'KODEX', 'KoAct', 'TIGER', 'RISE', 'KIWOOM', 'SOL', 'HANARO', '에셋플러스', 'PLUS', '마이티']

assert isin('426030') == 'KR7426030003' and isin('0015B0') == 'KR70015B0004'
