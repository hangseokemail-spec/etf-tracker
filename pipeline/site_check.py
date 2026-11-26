"""사이트 점검 — 잠금을 풀고 화면마다 표 줄 수·오류만 센다(내용은 출력하지 않음)."""
import asyncio
import functools
import http.server
import os
import threading

from playwright.async_api import async_playwright

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs')


def serve():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=ROOT)
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 8799), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()


async def main():
    serve()
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={'width': 1280, 'height': 900})
        errs = []
        pg.on('pageerror', lambda e: errs.append(type(e).__name__ + ': ' + str(e)[:120]))
        pg.on('console', lambda m: errs.append('console: ' + m.text[:120]) if m.type == 'error' and 'favicon' not in m.text else None)
        await pg.goto('http://127.0.0.1:8799/index.html')
        await pg.fill('#pw', os.environ['SITE_PASSWORD'])
        await pg.click('#unlock')
        await pg.wait_for_selector('#app:not([hidden])', timeout=30000)
        await pg.wait_for_timeout(800)
        cnt = lambda sel: pg.eval_on_selector_all(sel, 'els => els.length')
        print('기준일', await pg.inner_text('#d-open'))
        await pg.click('#d-open'); await pg.wait_for_timeout(300)
        print('달력에 기록 있는 날', await cnt('#cal button.d'))
        await pg.keyboard.press('Escape')
        print('성과표 ETF 줄', await cnt('#p-body tr:not(.bench)'), '비교 줄', await cnt('#p-body tr.bench'))
        for beat in ['QQQ', 'SPY', '']:
            await pg.select_option('#f-beat', beat)
            await pg.wait_for_timeout(300)
            print('이긴 ETF 필터', beat or '없음', '→', await cnt('#p-body tr:not(.bench)'))
        for tab in ['house', 'consensus', 'map', 'trades', 'etf']:
            await pg.click('.tab[data-tab=%s]' % tab)
            await pg.wait_for_timeout(500)
            if tab == 'house':
                print('운용사 카드', await cnt('.hcard'), await pg.eval_on_selector_all('.hcard .hn', 'e => e.map(x => x.textContent).join(", ")'))
                if await cnt('.hcard'):
                    await pg.click('.hcard')
                    await pg.wait_for_timeout(400)
                    print('  세부: 종목 막대', await cnt('#hs-chart rect'), 'ETF 줄', await cnt('#hs-etfs tr'))
            elif tab == 'consensus':
                print('합의 막대', await cnt('#c-chart rect'), '표', await cnt('#c-table tr'))
            elif tab == 'map':
                print('지도 칸', await cnt('#m-chart rect'))
            elif tab == 'trades':
                print('매매 줄', await cnt('#t-table tr'), '주간', await cnt('#t-weekly tr'))
            else:
                print('ETF 상세 보유 줄', await cnt('#e-table tr'), '수익률 줄', await cnt('#e-pbody tr'))
        days = await cnt('#cal button.d')
        if days > 1:   # 지난 날 하나 열어 보기
            await pg.click('#d-open'); await pg.click('#cal button.d >> nth=0'); await pg.wait_for_timeout(2500)
            print('지난 날', await pg.inner_text('#d-open'), '운용사 카드', await cnt('.hcard'), '메타', await pg.inner_text('#meta'))
        print('오류', len(errs))
        for e in errs[:10]:
            print('  ', e)
        await b.close()

asyncio.run(main())
