"""운용사 홈페이지에서 과거 보유종목(PDF)을 날짜별로 받아 쌓는다 (깃허브 액션, 집별로 따로 돈다).

python pipeline/backfill.py --house ACE --calendar cal.json --budget-min 300
  - 대상: 네이버 목록의 주식형 액티브 ETF 중 그 집 것(이름 앞 브랜드)
  - 날짜: 한국 거래일 달력(calendar.json)을 최근 → 과거 순서로. 다 받은 날은 건너뛴다(이어 받기).
  - 상장 전으로 넘어가 5거래일 연속 자료가 없으면 그 ETF는 끝.
  - 저장: data/hist/<코드>.json (SITE_PASSWORD 로 잠금). 로그에는 개수만.
python pipeline/backfill.py --house ACE --probe   → 최근일·옛날 하루씩만 받아 되는지 확인(개수만 출력)
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402
import sources as SRC  # noqa: E402
import registry as REG  # noqa: E402

UA = {'User-Agent': 'Mozilla/5.0 (personal research; daily once)'}
BRAND = {'TIME': 'TIME', 'ACE': 'ACE', 'KODEX': 'KODEX', 'KoAct': 'KoAct', 'TIGER': 'TIGER', 'RISE': 'RISE', 'KIWOOM': 'KIWOOM'}
STOP_EMPTY = 5


def get(url, data=None, headers=None):
    return SRC.http(url, data, headers)


def universe():
    """지금 추적 대상(state.json의 ETF)이 있으면 그것, 없으면 이름으로 고른 미국 관련 액티브."""
    try:
        st = vault.load(os.path.join(ROOT, 'data', 'state.json'), os.environ.get('SITE_PASSWORD') or '')
        if st and st.get('etfs'):
            return [(e['etf_code'], e['etf_name']) for e in st['etfs']]
    except Exception:
        pass
    raw = get('https://finance.naver.com/api/sise/etfItemList.nhn?etfType=0&targetColumn=market_sum&sortOrder=desc').decode('cp949', 'replace')
    items = json.loads(raw)['result']['etfItemList']
    ex = re.compile(r'채권|국채|혼합|TDF|머니마켓|CD1년|CD금리|자산배분|멀티에셋|국제금|은행채|금리|TIF')
    non_us = re.compile(r'차이나|중국|홍콩|인도|일본|베트남|유럽|대만')
    return [(i['itemcode'], i['itemname']) for i in items
            if '액티브' in i['itemname'] and not ex.search(i['itemname'])
            and ('미국' in i['itemname'] or (i['etfTabCode'] in (4, 7) and not non_us.search(i['itemname'])))]


def discover(house, codes):
    """코드 → 사이트 조회값. 목록에서 찾고, 못 찾으면 대응표(registry)."""
    out = {}
    try:
        if house == 'TIME':
            for cate in ('001', '002', '003'):
                html = get('https://timeetf.co.kr/m11_list.php?cate=' + cate).decode('utf-8', 'replace')
                for idx, body in re.findall(r'm11_view\.php\?idx=(\d+)[^>]*>(.*?)</a>', html, re.S):
                    m = re.search(r'\b(\d{6}|\d{4}[A-Z]\d)\b', re.sub(r'<[^>]+>', ' ', body))
                    if m:
                        out.setdefault(m.group(1), int(idx))
        elif house == 'ACE':
            j = json.loads(get('https://papi.aceetf.co.kr/api/funds?fundAreaCode=&fundType=&isAceEtfPlus=false&page=1&pensionType=&searchValue=&size=500&sort=WK1_ERN_RT_DESC&themeType='))
            for x in j.get('data') or j.get('content') or []:
                sc = x.get('stockCd') or ''
                if sc and x.get('fundCd'):
                    out[sc[3:9] if sc.startswith('KR7') else sc] = x['fundCd']
        elif house == 'KoAct':
            html = get('https://www.samsungactive.co.kr/etf/list.do').decode('utf-8', 'replace')
            for fid, tail in re.findall(r'view\.do\?id=(\w+)(.{0,600})', html, re.S):
                m = re.search(r'\b(\d{6}|\d{4}[A-Z]\d)\b', re.sub(r'<[^>]+>', ' ', tail))
                if m:
                    out.setdefault(m.group(1), fid)
        elif house == 'RISE':
            for p in range(1, 12):
                j = json.loads(get('https://kbam.co.kr/api/products/etfs?page=%d&size=500' % p))
                items = j.get('page_items') or []
                for x in items:
                    if x.get('krx_cd') and x.get('fund_cd'):
                        out[x['krx_cd']] = x['fund_cd']
                if not items or not (j.get('page_info') or {}).get('next_page'):
                    break
                time.sleep(0.5)
    except Exception as e:
        print('목록 찾기 실패:', house, type(e).__name__)
    res = {}
    for c in codes:
        if house == 'TIGER':
            res[c] = REG.isin(c)
        elif house == 'KIWOOM':
            res[c] = c
        elif c in out:
            res[c] = out[c]
        else:
            h, p = REG.source_of(c)
            if h == house:
                res[c] = p
    return res


def norm(rows):
    """국내 종목 키를 6자리 코드로 맞춘다('005930 KS EQUITY', 'KR7005930003' → '005930')."""
    out = []
    for r in rows:
        k = r['k']
        m = re.match(r'^([0-9A-Z]{6}) (KS|KQ|KP)( EQUITY)?$', k, re.I)
        if m:
            k = m.group(1)
        elif re.match(r'^KR7[0-9A-Z]{6}00\d$', k):
            k = k[3:9]
        out.append([k, r['q'], None if r['w'] is None else round(r['w'], 4), r['v'], r['n'], r['i']])
    return out


def load_hist(code, pw):
    return vault.load(os.path.join(ROOT, 'data', 'hist', code + '.json'), pw, None) or {'code': code, 'days': {}, 'names': {}, 'isin': {}, 'empty': [], 'first': None}


def save_hist(h, pw):
    vault.save(os.path.join(ROOT, 'data', 'hist', h['code'] + '.json'), h, pw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--house', required=True)
    ap.add_argument('--calendar', default=os.path.join(ROOT, 'data', 'calendar.json'))
    ap.add_argument('--budget-min', type=float, default=300)
    ap.add_argument('--since', default='20210101')
    ap.add_argument('--probe', action='store_true')
    a = ap.parse_args()
    t0 = time.time()
    house = a.house
    pw = os.environ.get('SITE_PASSWORD') or ''
    uni = [(c, n) for c, n in universe() if n.split()[0] == BRAND[house]]
    params = discover(house, [c for c, _ in uni])
    print('%s: 주식형 액티브 %d개, 조회값 찾음 %d개' % (house, len(uni), len(params)))
    cal = [d for d in json.load(open(a.calendar)) if d >= a.since]
    cal.sort(reverse=True)
    gap = REG.GAP.get(house, 1.2)
    if a.probe:
        ok = 0
        for c, _ in uni[:3]:
            if c not in params:
                continue
            for d in (cal[1], cal[min(len(cal) - 1, 250)]):
                try:
                    echo, rows = SRC.fetch(house, params[c], d, retries=2)
                    print('  %s %s: %d행, 날짜확인 %s' % (c, d, len(rows), 'O' if echo == d else ('-' if echo is None else 'X')))
                    ok += bool(rows)
                except RuntimeError as e:
                    print('  %s %s: 실패 %s' % (c, d, e))
                time.sleep(gap)
        print('PROBE', house, '성공', ok)
        return
    if not pw:
        sys.exit('SITE_PASSWORD 없음')
    H = {c: load_hist(c, pw) for c in params}
    done = {c: (h.get('first') is not None) for c, h in H.items()}
    streak = {c: 0 for c in params}
    n_req = n_rows = n_fail = 0
    last_save = time.time()
    for d in cal:
        if time.time() - t0 > a.budget_min * 60:
            break
        for c, p in params.items():
            h = H[c]
            if done[c] or d in h['days'] or d in h['empty']:
                continue
            try:
                echo, rows = SRC.fetch(house, p, d)
            except RuntimeError:
                n_fail += 1
                time.sleep(gap)
                continue
            n_req += 1
            if rows and (echo is None or echo == d):
                nr = norm(rows)
                for k, q, w, v, n, i in nr:
                    if n:
                        h['names'][k] = n
                    if i:
                        h['isin'][k] = i
                h['days'][d] = [r[:4] for r in nr]
                n_rows += len(rows)
                streak[c] = 0
            else:
                h['empty'].append(d)
                if h['days']:
                    streak[c] += 1
                    if streak[c] >= STOP_EMPTY:   # 상장 전까지 왔다
                        done[c] = True
                        h['first'] = min(h['days'])
            time.sleep(gap)
        if time.time() - last_save > 900:
            for h in H.values():
                save_hist(h, pw)
            last_save = time.time()
    for c, h in H.items():
        if not done[c] and cal and all(x in h['days'] or x in h['empty'] for x in cal):
            h['first'] = min(h['days']) if h['days'] else cal[-1]
        save_hist(h, pw)
    left = sum(1 for c in params if not done[c])
    print('%s: 요청 %d, 행 %d, 실패 %d, 아직 남은 ETF %d, 걸린 시간 %.0f분' % (house, n_req, n_rows, n_fail, left, (time.time() - t0) / 60))
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as fh:
            fh.write('left=%d\n' % left)


if __name__ == '__main__':
    main()
