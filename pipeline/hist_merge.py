"""운용사 사이트에서 받은 과거 보유(data/hist/*.json)로 매매 기록을 만든다.

- 같은 ETF의 이웃한 두 날짜 보유를 비교해 1좌당 수량 변화로 신규 편입·완전 편출·확대·축소를 찾는다.
- CU 좌수가 바뀐 날(공통 종목 수량비 중앙값이 1±15% 밖)은 그 비율로 보정한다.
- 금액 = 수량 변화/CU × 상장좌수 × 그날 1주 가격(평가금액/수량). 상장좌수는 지금 값을 쓴 어림치.
- ISIN으로만 온 미국 종목은 KODEX·KoAct 자료의 ISIN↔티커 짝으로 티커로 바꾼다.
"""
import glob
import os
import re
import statistics

import vault

STOCK = re.compile(r'^([A-Z]{1,6}(\.[A-Z])?|\d{6}|[0-9A-Z]{6})$')
SKIP = re.compile(r'CASH|KRD0|INDEX|FUT|원화|현금|예금|설정')
MIN_W, CU_JUMP, CA_Q, CA_W = 0.05, 0.15, 0.30, 0.12
KEEP_DAYS = 260
MIN_CHANGE = 0.02   # 2% 미만 수량 변화는 잔물결로 보고 뺀다


def load_all(root, pw):
    H = {}
    for p in glob.glob(os.path.join(root, 'data', 'hist', '*.json')):
        try:
            h = vault.load(p, pw)
        except Exception:
            continue
        if h and h.get('days'):
            H[h['code']] = h
    return H


def isin_map(H):
    m = {}
    for h in H.values():
        for k, i in (h.get('isin') or {}).items():
            if i and re.match(r'^[A-Z.]{1,7}$', k):
                m[i] = k
    return m


def trades(H, emeta, names):
    """emeta: {code: {'cu':, 'shares':}} → (trade 목록, 이름 보탬)"""
    im = isin_map(H)
    out, add_names = [], {}
    for code, h in H.items():
        meta = emeta.get(code) or {}
        cu, shares = meta.get('cu') or 0, meta.get('shares') or 0
        days = sorted(h['days'])[-(KEEP_DAYS + 1):]
        def pos(d):
            p = {}
            for k, q, w, v in h['days'][d]:
                k = im.get(k, k)
                if SKIP.search(k) or not STOCK.match(k) or not q:
                    continue
                a = p.setdefault(k, [0.0, 0.0, 0.0])
                a[0] += q
                a[1] += w or 0
                a[2] += v or 0
            return p
        for k, n in (h.get('names') or {}).items():
            k2 = im.get(k, k)
            if k2 not in names and n:
                add_names[k2] = n
        prev = None
        for d in days:
            cur = pos(d)
            if prev is not None:
                d0, p0 = prev
                ratios = [cur[k][0] / p0[k][0] for k in cur if k in p0 and p0[k][0] > 0 and cur[k][0] > 0]
                scale = statistics.median(ratios) if len(ratios) >= 5 else 1.0
                if abs(scale - 1) <= CU_JUMP:
                    scale = 1.0
                for k in set(p0) | set(cur):
                    a, b = p0.get(k), cur.get(k)
                    q0 = a[0] * scale if a else 0.0
                    q1 = b[0] if b else 0.0
                    w0, w1 = (a[1] if a else 0.0), (b[1] if b else 0.0)
                    if max(w0, w1) < MIN_W:
                        continue
                    if q0 == 0:
                        act = 'NEW'
                    elif q1 == 0:
                        act = 'EXIT'
                    elif q1 > q0 * (1 + MIN_CHANGE):
                        act = 'ADD'
                    elif q1 < q0 * (1 - MIN_CHANGE):
                        act = 'TRIM'
                    else:
                        continue
                    if act in ('ADD', 'TRIM') and w0 > 0 and abs(q1 / q0 - 1) >= CA_Q and abs(w1 / w0 - 1) < CA_W:
                        act = 'CA?'
                    px = (b[2] / b[0]) if (b and b[0]) else ((a[2] / a[0]) if (a and a[0]) else 0)
                    krw = 0 if act == 'CA?' or not cu else (q1 - q0) / cu * shares * px
                    iso = lambda s: '%s-%s-%s' % (s[:4], s[4:6], s[6:])
                    out.append(dict(d=iso(d), p=iso(d0), e=code, t=k, a=act,
                                    q0=round(q0 / cu, 8) if cu else round(q0, 4), q1=round(q1 / cu, 8) if cu else round(q1, 4),
                                    krw=round(krw), w0=round(w0, 3), w1=round(w1, 3), src='site'))
            prev = (d, cur)
    return out, add_names


def merge(daily_trades, site_trades):
    """같은 (날짜, ETF)에 사이트 자료가 있으면 그걸 쓰고, 없으면 매일 수집 추정을 쓴다."""
    have = {(t['d'], t['e']) for t in site_trades}
    keep = [t for t in daily_trades if (t['d'], t['e']) not in have and t.get('src') != 'site']
    return sorted(keep + site_trades, key=lambda t: (t['d'], t['e'], t['t']))
