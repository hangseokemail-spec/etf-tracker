"""운용사 홈페이지 접속 시험(서버, 서울) — O-etf-4(2026-12-02).

클라우드 세션은 몇몇 운용사 사이트(PLUS·마이티·RISE·키움)에 닿지 않아, 서버가 공개 페이지를 대신 열어 본다.
보통 브라우저처럼 한 번씩 GET만 한다(로그인·우회 없음, 인증서 검증 그대로). 결과는 비공개 원장에만.

  python3 et/pipeline/probe_web.py --urls et/pipeline/probe_urls.json --out snap/etf/probe

out/index.json  : 주소마다 상태·걸린 초·길이·오류
out/<id>.html   : 본문 앞 600KB
out/<id>.js.txt : 그 페이지가 부르는 같은 사이트 스크립트에서 pdf·excel·구성종목·api 낱말이 든 줄만
"""
import argparse
import json
import os
import re
import time
import urllib.parse
import urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
      'Accept-Language': 'ko-KR,ko;q=0.9'}
PAT = re.compile(r'pdf|excel|xls|holding|구성|/api/|\.do\b|ajax', re.I)


def get(url, timeout):
    t0 = time.time()
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(2_000_000)
            return {'status': r.status, 'final': r.geturl(), 'sec': round(time.time() - t0, 1), 'len': len(body),
                    'ctype': r.headers.get('Content-Type', '')}, body
    except urllib.error.HTTPError as e:
        return {'status': e.code, 'sec': round(time.time() - t0, 1), 'err': 'HTTP %s' % e.code}, e.read(200_000) or b''
    except Exception as e:
        return {'status': None, 'sec': round(time.time() - t0, 1), 'err': (type(e).__name__ + ' ' + str(getattr(e, 'reason', '') or e))[:160]}, b''


def browser(items, out):
    """보통 크롬(인증서 검증 그대로 — 크롬은 빠진 중간 인증서를 AIA로 스스로 받는다)으로 페이지를 열고, 그 페이지 안에서 fetch."""
    from playwright.sync_api import sync_playwright
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(user_agent=UA['User-Agent'], locale='ko-KR')
        for it in items:
            t0 = time.time()
            r = {'url': it['url']}
            try:
                resp = pg.goto(it['url'], timeout=it.get('timeout', 30) * 1000, wait_until='domcontentloaded')
                r['status'] = resp.status if resp else None
                if it.get('post'):
                    txt = pg.evaluate("""async ([u, f]) => { const r = await fetch(u, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8', 'X-Requested-With': 'XMLHttpRequest'}, body: new URLSearchParams(f).toString()}); return r.status + ' ' + (await r.text()); }""", [it['post']['url'], it['post']['form']])
                    r['post'] = txt[:3]
                    open(os.path.join(out, it['id'] + '.post.txt'), 'w', encoding='utf-8').write(txt[:300_000])
            except Exception as e:
                r['err'] = (type(e).__name__ + ' ' + str(e))[:200]
            r['sec'] = round(time.time() - t0, 1)
            res[it['id']] = r
        b.close()
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--urls', required=True)
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    items = json.load(open(a.urls, encoding='utf-8'))
    res = {'made_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'items': {}}
    br = [it for it in items if it.get('browser')]
    if br:
        try:
            res['items'].update(browser(br, a.out))
        except Exception as e:
            res['browser_err'] = (type(e).__name__ + ' ' + str(e))[:200]
    for it in items:
        if it.get('browser'):
            continue
        meta, body = get(it['url'], it.get('timeout', 30))
        meta['url'] = it['url']
        if body:
            open(os.path.join(a.out, it['id'] + '.html'), 'wb').write(body[:600_000])
        if body and 'html' in (meta.get('ctype') or 'html'):
            html = body.decode('utf-8', 'replace')
            base = meta.get('final') or it['url']
            host = urllib.parse.urlsplit(base).hostname
            srcs = []
            for s in re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html, re.I):
                u = urllib.parse.urljoin(base, s)
                if urllib.parse.urlsplit(u).hostname == host and u not in srcs:
                    srcs.append(u)
            lines = []
            for u in srcs[:20]:
                m2, js = get(u, 20)
                txt = js.decode('utf-8', 'replace') if js else ''
                hits = [ln.strip()[:400] for ln in re.split(r'[\n;]', txt) if PAT.search(ln)]
                lines.append('## %s %s %d줄' % (u, m2.get('status'), len(hits)))
                lines += hits[:300]
                time.sleep(0.5)
            # 페이지 안 인라인 스크립트·링크에서도
            hits = [ln.strip()[:400] for ln in re.split(r'[\n]', html) if PAT.search(ln)]
            lines.append('## (페이지 본문) %d줄' % len(hits))
            lines += hits[:400]
            open(os.path.join(a.out, it['id'] + '.js.txt'), 'w', encoding='utf-8').write('\n'.join(lines)[:300_000])
            meta['scripts'] = len(srcs)
        res['items'][it['id']] = meta
        time.sleep(1.0)
    json.dump(res, open(os.path.join(a.out, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: (v.get('status'), v.get('sec'), v.get('len'), v.get('err')) for k, v in res['items'].items()}, ensure_ascii=False))


if __name__ == '__main__':
    main()
