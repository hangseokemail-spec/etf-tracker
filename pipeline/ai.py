"""AI 해석(Claude API) — 새 ETF 분류와 운용사 카드 요약. 숫자는 코드가, AI는 글·분류만(통합 계획 1절).

설정은 웹앱 'AI 설정' 창 → 공개키 봉인 → 우편함(data/inbox) → inbox.py가 data/ai.json(사이트 비밀번호로 잠금)에 넣는다.
  data/ai.json       {key, model, house, classify, off, set_at}   ← 키는 여기에만. 로그·묶음·커밋 메시지에 쓰지 않는다
  data/ai_notes.json {class: {코드: {...}}, house: {날짜: {운용사: 글}}, status: {...}}
AI에 보내는 것: ETF 이름·운용사·구성 종목 이름과 비중(공개된 PDF/WiseReport 자료), 그날 산·판 종목 이름.
한투 API에서 받은 가격·금액·수익률은 보내지 않는다(개인 용도 약관).
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402

CFG = os.path.join(ROOT, 'data', 'ai.json')
NOTES = os.path.join(ROOT, 'data', 'ai_notes.json')
KST = datetime.timezone(datetime.timedelta(hours=9))
DEFAULT_MODEL = 'claude-sonnet-5-5'
STRATS = ('주식', '커버드콜·옵션', '재간접(ETF 편입)')
USED = {'in': 0, 'out': 0}   # 이번 실행에서 쓴 토큰(로그·상태에 남김)


def now():
    return datetime.datetime.now(KST).strftime('%Y-%m-%d %H:%M')


def config(pw):
    c = vault.load(CFG, pw, None) or {}
    if not c.get('key') or c.get('off'):
        return None
    c.setdefault('model', DEFAULT_MODEL)
    c.setdefault('house', True)
    c.setdefault('classify', True)
    return c


def save_config(pw, new):
    """우편함에서 온 설정을 합친다. key가 비어 있으면 예전 키를 그대로 둔다(모델만 바꾸기)."""
    old = vault.load(CFG, pw, None) or {}
    c = dict(old)
    for k in ('model', 'house', 'classify', 'off'):
        if k in new:
            c[k] = new[k]
    if new.get('key'):
        c['key'] = str(new['key']).strip()
    if new.get('forget'):
        c.pop('key', None)
    c['set_at'] = now()
    vault.save(CFG, c, pw)
    return c


def notes(pw):
    n = vault.load(NOTES, pw, None) or {}
    n.setdefault('class', {})
    n.setdefault('house', {})
    n.setdefault('status', {})
    return n


def public_status(pw):
    """웹앱에 보일 상태(키는 빼고)."""
    c = vault.load(CFG, pw, None) or {}
    st = notes(pw)['status']
    return dict(on=bool(c.get('key')) and not c.get('off'), has_key=bool(c.get('key')), model=c.get('model') or DEFAULT_MODEL,
                house=c.get('house', True), classify=c.get('classify', True), set_at=c.get('set_at'),
                last=st.get('last'), err=st.get('err'))


def _status(n, **kw):
    n['status'].update(kw)


def call(cfg, system, user, max_tokens=4000):
    body = json.dumps(dict(model=cfg['model'], max_tokens=max_tokens, system=system,
                           messages=[dict(role='user', content=user)])).encode()
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=body, method='POST', headers={
        'x-api-key': cfg['key'], 'anthropic-version': '2023-06-01', 'content-type': 'application/json'})
    last = None
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.load(r)
            u = d.get('usage') or {}
            USED['in'] += u.get('input_tokens') or 0
            USED['out'] += u.get('output_tokens') or 0
            return ''.join(b.get('text', '') for b in d.get('content', []) if b.get('type') == 'text')
        except urllib.error.HTTPError as e:
            msg = ''
            try:
                msg = (json.load(e).get('error') or {}).get('message', '')[:120]
            except Exception:
                pass
            last = 'HTTP %d %s' % (e.code, msg)
            if e.code in (400, 401, 403, 404):   # 키·모델 이름 문제는 다시 해도 같다
                break
            time.sleep(15 * (i + 1))
        except Exception as e:
            last = type(e).__name__
            time.sleep(15 * (i + 1))
    raise RuntimeError(last or '응답 없음')


def _json(text):
    m = re.search(r'\{.*\}', text or '', re.S)
    if not m:
        raise ValueError('JSON 없음')
    return json.loads(m.group(0))


SYS_CLASS = (
    '너는 국내 상장 액티브 ETF를 분류하는 분석가다. 주어진 ETF 이름·운용사·구성 종목만 보고 판단한다. 모르는 사실을 지어내지 않는다.\n'
    '각 ETF마다 다음을 정한다.\n'
    '- strategy: "주식"(주식을 직접 담아 운용) / "커버드콜·옵션"(콜옵션 매도·버퍼·프리미엄 등 옵션 전략) / "재간접(ETF 편입)"(자산 대부분이 다른 ETF) 중 하나\n'
    '- themes: 이 ETF가 무엇에 거는지 짧은 한국어 낱말 1~3개(예: AI, 반도체, 빅테크, 배당, 우주, 원자력, 바이오). 이름과 구성 종목이 함께 말하는 것만\n'
    '- us: 미국 주식과 연관된 ETF인가(true/false)\n'
    '- why: 판단 근거 한 문장(한다체, 40자 안팎)\n'
    '답은 JSON 하나만: {"<코드>": {"strategy": "...", "themes": ["..."], "us": true, "why": "..."}, ...}'
)

SYS_HOUSE = (
    '너는 국내 액티브 ETF 운용역들의 생각을 읽는 분석가다. 운용사마다 그 운용사 주식형 ETF들을 합친 보유(순자산 가중 비중)와 '
    '그날 직접 사고판 종목이 주어진다. 운용사 카드에 들어갈 요약을 쓴다.\n'
    '규칙: 한국어 한다체, 1~2문장, 합쳐 110자 안. 이 운용사가 지금 무엇에 걸고 있는지(집중 분야·핵심 종목)와 '
    '그날 사고판 것이 있으면 그 방향을 담는다. 주어진 숫자(비중)만 쓰고 새 숫자를 만들지 않는다. '
    '매수·매도 권유, 전망, 수익률 언급은 하지 않는다. "~를 다룬다" 같은 설명문이 아니라 생각을 한 문장으로 말한다. 말줄임표로 끝내지 않는다.\n'
    '답은 JSON 하나만: {"<운용사>": "요약", ...}'
)


def classify(pw, E, F, names, force=False):
    """분류가 없는 ETF(새로 나온 것)만 분류한다. 돌아온 값: 새로 분류한 수."""
    cfg = config(pw)
    if not cfg or not cfg.get('classify'):
        return 0
    n = notes(pw)
    todo = [e for e in E if force or e['etf_code'] not in n['class']]
    if not todo:
        return 0
    by = {}
    for r in F or []:
        by.setdefault(r['etf_code'], []).append(r)
    done = 0
    for i in range(0, len(todo), 25):
        part = todo[i:i + 25]
        lines = []
        for e in part:
            rows = sorted(by.get(e['etf_code'], []), key=lambda r: -(float(r.get('weight_pct') or 0)))[:12]
            hs = ', '.join('%s %.1f%%' % (r.get('security_name_kr') or names.get(r.get('ticker'), '') or r.get('security_name_en') or r.get('ticker') or '?',
                                         float(r.get('weight_pct') or 0)) for r in rows)
            lines.append('- %s | %s | %s | 규칙 분류: %s | 구성: %s' % (e['etf_code'], e['etf_name'], e.get('house', ''), e.get('strategy') or '주식', hs or '(없음)'))
        try:
            out = _json(call(cfg, SYS_CLASS, '다음 ETF들을 분류해 줘.\n' + '\n'.join(lines)))
        except Exception as ex:
            _status(n, err='새 ETF 분류 실패: %s (%s)' % (ex, now()))
            vault.save(NOTES, n, pw)
            print('AI 분류 실패:', ex)
            return done
        for e in part:
            o = out.get(e['etf_code'])
            if not isinstance(o, dict):
                continue
            st = o.get('strategy') if o.get('strategy') in STRATS else None
            n['class'][e['etf_code']] = dict(strategy=st, themes=[str(t)[:12] for t in (o.get('themes') or [])][:3],
                                             us=bool(o.get('us', True)), why=str(o.get('why') or '')[:120],
                                             rule=e.get('strategy') or '주식', model=cfg['model'], at=now())
            done += 1
    _status(n, err=None)
    vault.save(NOTES, n, pw)
    print('AI 분류', done, '개 / 토큰 입력', USED['in'], '출력', USED['out'])
    return done


def apply_class(pw, E):
    """AI가 정한 전략으로 규칙 분류를 바꾼다(규칙 값은 strategy_rule에 남김). 바뀐 수를 돌려준다."""
    cls = notes(pw)['class']
    ch = 0
    for e in E:
        c = cls.get(e['etf_code'])
        if not c:
            continue
        e['themes'] = c.get('themes') or []
        st = c.get('strategy')
        if st and st != (e.get('strategy') or '주식'):
            e.setdefault('strategy_rule', e.get('strategy') or '주식')
            e['strategy'] = st
            ch += 1
    return ch


def summarize(pw, D, house_rows, force=False):
    """운용사 카드 요약(그날 한 번). 이미 있으면 건너뛴다."""
    cfg = config(pw)
    if not cfg or not cfg.get('house') or not house_rows:
        return 0
    n = notes(pw)
    if n['house'].get(D) and not force:
        return 0
    lines = []
    for r in house_rows:
        top = ', '.join('%s %.1f%%' % (nm, w) for _, nm, w in json.loads(r['top'])[:8])
        buys = ', '.join(nm for _, nm, _ in json.loads(r['buys'])[:5])
        sells = ', '.join(nm for _, nm, _ in json.loads(r['sells'])[:5])
        etfs = ', '.join(nm for _, nm, _ in json.loads(r['etfs'])[:6])
        lines.append('■ %s\n  ETF: %s\n  크게 든 종목(가중 비중): %s\n  그날 산 것: %s\n  그날 판 것: %s'
                     % (r['house'], etfs, top or '없음', buys or '없음', sells or '없음'))
    try:
        out = _json(call(cfg, SYS_HOUSE, '기준일 %s. 운용사별 요약을 써 줘.\n%s' % (D, '\n'.join(lines))))
    except Exception as ex:
        _status(n, err='운용사 요약 실패: %s (%s)' % (ex, now()))
        vault.save(NOTES, n, pw)
        print('AI 요약 실패:', ex)
        return 0
    houses = {r['house'] for r in house_rows}
    got = {h: str(t).strip()[:200] for h, t in out.items() if h in houses and str(t).strip()}
    if got:
        n['house'][D] = dict(model=cfg['model'], at=now(), text=got)
    _status(n, err=None, last=dict(date=D, n_house=len(got), at=now(), model=cfg['model'], tok_in=USED['in'], tok_out=USED['out']))
    vault.save(NOTES, n, pw)
    print('AI 운용사 요약', len(got), '곳 / 토큰 입력', USED['in'], '출력', USED['out'])
    return len(got)


def bundle_part(pw, D):
    """사이트 묶음·하루 조각에 넣을 것(키 없음)."""
    n = notes(pw)
    h = n['house'].get(D) or {}
    return dict(status=public_status(pw), house=h.get('text') or {}, house_model=h.get('model'),
                cls={k: {kk: v.get(kk) for kk in ('strategy', 'themes', 'us', 'why', 'rule', 'model')} for k, v in n['class'].items()})


def bq_rows(pw, D):
    n = notes(pw)
    h = n['house'].get(D) or {}
    rows = [dict(date=D, kind='house', key=k, model=h.get('model'), text=v, made_at=datetime.datetime.utcnow().isoformat())
            for k, v in (h.get('text') or {}).items()]
    return rows
