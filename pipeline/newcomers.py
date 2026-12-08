"""새로 상장한 액티브 ETF 찾기 — O-etf-신규편입 (2026-12-08 선생님 "액티브 etf들 만약 새로 나오면 그것도 바로 편입하여 분석할 수 있는 시스템 필요").

범위는 원래 날마다 네이버 ETF 전체 목록에서 다시 고르므로, 규칙(액티브·주식형·미국 관련)에 맞는 새 ETF는 그날 수집에 저절로 들어간다.
이 모듈은 그걸 '보이게' 한다: 네이버 액티브 주식형 전체를 원장 장부와 대조해 처음 보는 코드를 신규로 적고, 날마다 상태를 다시 매긴다.

  장부: 비공개 원장 seoks-ledger snap/etf/universe/seen.json
    {"seeded": "YYYY-MM-DD", "updated": "...", "etfs": {코드: {name, house, first, last, status, why, src, need_src, tab}}}
    first = 처음 본 날(첫 실행 때 이미 있던 것은 "seed" — 신규로 치지 않음), last = 마지막으로 네이버 목록에 있던 날
  상태(status): 편입(그날 미국 주식 보유가 판에 들어감) · 보유 대기(규칙엔 맞는데 아직 보유 자료·미국 종목이 없음)
               · 제외(why: 커버드콜·옵션 / 재간접 / 미국 비중 50% 미만·다른 나라)
  원천(src): site(운용사 홈페이지 그날) · wisereport(하루 늦음) · '' / need_src = 편입·보유 대기인데 자동으로 홈페이지 원천을 못 찾음
             → 허브 board.py가 hq에 편지 한 장(전략실이 registry.py에 대응표 한 줄)
공개 저장소에는 결과를 두지 않는다(원장에만). ETF 이름·코드·운용사는 상장 공시라 판(board.json)에 실려도 된다.
"""
import datetime as dt
import json
import os

RECENT_DAYS = 30          # 이 기간 안에 처음 본 ETF를 '신규'로 판에 싣는다
AUTO_HOUSES = {'TIGER', 'KIWOOM', 'SOL', 'KoAct', 'ACE'}   # 대응표 없이도 이름·목록으로 원천을 찾는 집(us_changes.collect)


def _load(path):
    try:
        return json.load(open(path, encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def update(ledger, items, dim_rows, snap, probe, today, source_of=None):
    """items = 네이버 목록 중 액티브 주식형(collect_active_etf.is_equity_active) 전체,
    dim_rows = 수집 결과 dim_etf(미국 관련으로 고른 것, strategy 칸), snap = us_changes.snapshot(판에 들어갈 미국 주식 보유),
    probe = 코드 → 홈페이지 결과 문자열. 돌려주는 값 = 최근 RECENT_DAYS 안 신규 목록(판·결과 json용)."""
    path = os.path.join(ledger, 'snap', 'etf', 'universe', 'seen.json')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    book = _load(path)
    seen = book.get('etfs') or {}
    seed = not seen
    dim = {r['etf_code']: r for r in dim_rows or []}
    t0 = dt.date.fromisoformat(today)
    for i in items:
        code, name = i['itemcode'], i.get('itemname') or ''
        e = seen.get(code)
        if not e:
            e = seen[code] = {'name': name, 'first': 'seed' if seed else today, 'tab': i.get('etfTabCode')}
        e['name'], e['last'] = name, today
        if e['first'] == 'seed':
            continue   # 씨앗(첫 실행 때 이미 있던 것)은 상태를 매기지 않는다 — 판이 원래대로 보여 줌
        try:
            if (t0 - dt.date.fromisoformat(e['first'])).days > RECENT_DAYS:
                continue
        except ValueError:
            continue
        d = dim.get(code)
        brand = name.split(' ')[0]
        e['house'] = (d or {}).get('house') or brand
        if code in snap:
            e['status'], e['why'] = '편입', ''
            e['src'] = snap[code].get('src') or ''
        elif d and d.get('strategy') and d['strategy'] != '주식':
            e['status'], e['why'], e['src'] = '제외', d['strategy'], ''
        elif d and d.get('holdings_src'):   # 보유는 받았는데 미국 개별 주식이 없음(선물·ETF·국내 위주) — 날마다 다시 매김
            e['status'], e['why'], e['src'] = '제외', '보유에 미국 개별 주식 없음(선물·ETF·국내 위주)', d.get('holdings_src') or ''
        elif d:
            e['status'], e['why'], e['src'] = '보유 대기', '보유 자료 아직 없음', ''
        elif '미국' in name:   # 규칙상 들어와야 하는데 수집 결과에 없음 = 그날 받기 실패(다음 회차 다시)
            e['status'], e['why'], e['src'] = '보유 대기', '그날 수집 실패 — 다음 회차 다시', ''
        else:
            e['status'], e['why'], e['src'] = '제외', '미국 비중 50% 미만·다른 나라 위주', ''
        h = None
        if source_of:
            try:
                h, _ = source_of(code)
            except Exception:
                h = None
        e['need_src'] = (e['status'] == '편입' or (e['status'] == '보유 대기' and bool(d))) and not h and brand not in AUTO_HOUSES
        e['probe'] = probe.get(code, '')
    book = {'seeded': book.get('seeded') or today, 'updated': dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime('%Y-%m-%d %H:%M KST'),
            'recent_days': RECENT_DAYS, 'etfs': seen}
    json.dump(book, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
    return recent(book, today)


def recent(book, today):
    t0 = dt.date.fromisoformat(today)
    out = []
    for code, e in (book.get('etfs') or {}).items():
        f = e.get('first')
        if not f or f == 'seed':
            continue
        try:
            age = (t0 - dt.date.fromisoformat(f)).days
        except ValueError:
            continue
        if age <= RECENT_DAYS:
            out.append(dict(code=code, name=e.get('name'), house=e.get('house'), first=f, days=age, status=e.get('status'),
                            why=e.get('why') or '', src=e.get('src') or '', need_src=bool(e.get('need_src'))))
    return sorted(out, key=lambda x: (x['first'], x['code']), reverse=True)
