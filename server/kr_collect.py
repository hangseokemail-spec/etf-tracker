#!/usr/bin/env python3
"""한국 서버(구구탑 서버, AWS 서울)에서 도는 수집기.

깃허브 러너(해외 IP)를 막는 운용사(TIGER·KoAct·RISE·KIWOOM) 홈페이지에서 그날 보유(PDF)를 받아
우편함 공개키로 봉인해 etf-tracker 저장소 data/inbox/ 에 올린다. 올리면 액션 '우편함 열기'가
data/hist 에 합치고 사이트를 다시 만든다.

- 서버에는 사이트 비밀번호·한투 키가 없다. 공개키(봉인만 가능)와 저장소 쓰기 토큰 하나만 있다.
- 10분마다 불리지만 한국 시간 평일 16:30~20:30에만 일하고, 그날 다 보낸 ETF는 다시 받지 않는다.
- 돌 때마다 저장소의 최신 코드(이 파일·sources.py·registry.py·공개키)를 받아 둔다 → 고칠 일이 생겨도 서버에 다시 들어갈 필요가 없다.

사용: python kr_collect.py [--date YYYY-MM-DD] [--dry]   (--dry: 받기만 하고 올리지 않음)
"""
import argparse
import base64
import datetime
import gzip
import json
import os
import sys
import time
import urllib.request

HOME = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HOME)
KST = datetime.timezone(datetime.timedelta(hours=9))
REPO = 'hangseokemail-spec/etf-tracker'
HOUSES = ['TIGER', 'KoAct', 'RISE', 'KIWOOM']
STATE = os.path.join(HOME, 'state.json')
LOG = os.path.join(HOME, 'log.txt')


def log(*a):
    line = '%s %s' % (datetime.datetime.now(KST).strftime('%m-%d %H:%M'), ' '.join(str(x) for x in a))
    print(line)
    try:
        with open(LOG, 'a') as fh:
            fh.write(line + '\n')
        if os.path.getsize(LOG) > 300_000:   # 오래된 줄 정리
            lines = open(LOG).read().splitlines()[-1000:]
            open(LOG, 'w').write('\n'.join(lines) + '\n')
    except OSError:
        pass


def token():
    p = os.path.join(HOME, 'token')
    return open(p).read().strip() if os.path.exists(p) else ''


def seal(obj):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    pub = serialization.load_pem_public_key(open(os.path.join(HOME, 'inbox_pub.pem'), 'rb').read())
    oaep = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False).encode(), mtime=0)
    key, iv = AESGCM.generate_key(256), os.urandom(12)
    b = lambda x: base64.b64encode(x).decode('ascii')
    return {'v': 1, 'ek': b(pub.encrypt(key, oaep)), 'iv': b(iv), 'ct': b(AESGCM(key).encrypt(iv, raw, None))}


def upload(name, sealed):
    """저장소 data/inbox/<name> 로 올린다(깃허브 REST)."""
    body = json.dumps({'message': '우편함: 한국 서버 그날 보유 %s' % name,
                       'content': base64.b64encode(json.dumps(sealed).encode()).decode('ascii')}).encode()
    req = urllib.request.Request('https://api.github.com/repos/%s/contents/data/inbox/%s' % (REPO, name), data=body, method='PUT',
                                 headers={'Authorization': 'Bearer ' + token(), 'Accept': 'application/vnd.github+json',
                                          'User-Agent': 'etf-tracker-kr-collector'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.status


def target(now):
    if now.weekday() >= 5:
        return None
    return now.date().isoformat()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default='')
    ap.add_argument('--dry', action='store_true')
    a = ap.parse_args()
    now = datetime.datetime.now(KST)
    day = a.date or target(now)
    if not a.date and (day is None or not (16 * 60 + 30 <= now.hour * 60 + now.minute <= 20 * 60 + 30)):
        return   # 일하는 시간이 아님(10분마다 불림)
    import registry as REG
    import sources as SRC
    st = {}
    try:
        st = json.load(open(STATE))
    except (OSError, ValueError):
        pass
    done = set(st.get(day, []))
    d = day.replace('-', '')
    etfs, n_try, n_fail = {}, 0, 0
    for house in HOUSES:
        fails = 0
        for code in REG.codes_of(house):
            if code in done:
                continue
            if fails >= 2:   # 그 집 사이트가 지금 안 열림 → 다음 회차(10분 뒤)에
                log(house, '사이트가 안 열려 이번엔 건너뜀')
                break
            _, param = REG.source_of(code)
            n_try += 1
            try:
                echo, rows = SRC.fetch(house, param, d, retries=2)
            except RuntimeError as e:
                n_fail += 1
                fails += 1
                log(house, code, '실패', e)
                time.sleep(REG.GAP.get(house, 1.2))
                continue
            if rows and (echo is None or echo == d):
                etfs[code] = {'days': {d: [[r['k'], r['q'], r['w'], r['v']] for r in rows]},
                              'names': {r['k']: r['n'] for r in rows if r['n']}}
            time.sleep(REG.GAP.get(house, 1.2))
    if not etfs:
        if n_try:
            log(day, '아직 올라온 것 없음(확인 %d, 실패 %d)' % (n_try, n_fail))
        return
    if a.dry:
        log(day, '받음(올리지 않음)', len(etfs), '개:', ' '.join(sorted(etfs)))
        return
    name = 'kr-%s-%s.sealed.json' % (d, now.strftime('%H%M%S'))
    st_code = upload(name, seal({'house': '한국 서버', 'etfs': etfs}))
    st[day] = sorted(done | set(etfs))
    for k in sorted(st)[:-10]:   # 최근 열흘치만 기억
        st.pop(k)
    json.dump(st, open(STATE, 'w'))
    log(day, '보냄', len(etfs), '개 (HTTP %s), 그날 누적 %d개' % (st_code, len(st[day])))


if __name__ == '__main__':
    main()
