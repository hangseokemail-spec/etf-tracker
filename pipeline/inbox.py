"""밖에서 모은 자료를 비밀번호 없이 안전하게 들여오는 '우편함'.

- keygen (액션): RSA-3072 키 한 쌍을 만든다. 공개키는 pipeline/inbox_pub.pem(공개),
  개인키는 data/inbox_key.json(SITE_PASSWORD로 잠금).
- seal (아무 데서나): 공개키로 파일을 봉인한다 → data/inbox/<이름>.sealed.json
  (임의 AES-256 키로 gzip JSON을 암호화하고, 그 키를 RSA-OAEP로 감쌈). 공개 저장소에 올려도 안전.
- open (액션): 개인키로 우편함을 열어 data/hist/<코드>.json 에 합치고 우편함 파일을 지운다.

사용:
  python pipeline/inbox.py keygen
  python pipeline/inbox.py seal <원본.json> <이름>
  python pipeline/inbox.py open
원본 형식: {"house": "KoAct", "etfs": {"<코드>": {"days": {"YYYYMMDD": [[키, CU당수량, 비중%, 평가금액]]}, "names": {키: 이름}}}}
  + 선택 "replace": ["YYYYMMDD", …] — 그 날짜는 이미 있어도 덮어씀(원천을 WiseReport → 운용사 홈페이지로 바꾼 날, 12/3 O-etf-5).
※ 2026-11-28 폐간으로 '우편함 열기' 액션은 꺼져 있다(켜지 않음). Active ETF 판(서버 us_changes.py)은 이 우편함을 읽지 않는다 —
  서버가 못 닿는 집(RISE)의 그날 보유는 봉인하지 않은 같은 원본 형식으로 비공개 원장 seoks-ledger snap/etf/home/<집>-<YYYYMMDD>.json 에
  올린다(us_changes.py 머리 '집 컴퓨터 원천', CLAUDE.md 폐간 블록 O-etf-5).
"""
import base64
import glob
import gzip
import json
import os
import re
import sys

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402
import ai as AI  # noqa: E402

PUB = os.path.join(HERE, 'inbox_pub.pem')
PRIV = os.path.join(ROOT, 'data', 'inbox_key.json')
BOX = os.path.join(ROOT, 'data', 'inbox')
OAEP = padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
b64 = lambda x: base64.b64encode(x).decode('ascii')


def keygen():
    if os.path.exists(PUB) and os.path.exists(PRIV):
        print('키가 이미 있어요')
        return
    k = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    vault.save(PRIV, {'pem': pem}, os.environ['SITE_PASSWORD'])
    with open(PUB, 'wb') as f:
        f.write(k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    print('우편함 키를 만들었어요')


def seal(src, name):
    pub = serialization.load_pem_public_key(open(PUB, 'rb').read())
    raw = gzip.compress(open(src, 'rb').read(), mtime=0)
    key, iv = AESGCM.generate_key(256), os.urandom(12)
    out = {'v': 1, 'ek': b64(pub.encrypt(key, OAEP)), 'iv': b64(iv), 'ct': b64(AESGCM(key).encrypt(iv, raw, None))}
    os.makedirs(BOX, exist_ok=True)
    path = os.path.join(BOX, re.sub(r'[^\w.-]', '_', name) + '.sealed.json')
    json.dump(out, open(path, 'w'))
    print('봉인', path, os.path.getsize(path), 'bytes')


def norm_key(k):
    k = re.sub(r'\s+', ' ', str(k or '').strip())
    m = re.match(r'^([A-Z0-9.\-/]+) (US|UW|UN|UQ)( EQUITY)?$', k, re.I)
    if m:
        return m.group(1).upper().replace('/', '.')
    m = re.match(r'^([0-9A-Z]{6}) (KS|KQ|KP)( EQUITY)?$', k, re.I)
    if m:
        return m.group(1)
    if re.match(r'^KR7[0-9A-Z]{6}00\d$', k):
        return k[3:9]
    return k


def open_box():
    pw = os.environ['SITE_PASSWORD']
    files = sorted(glob.glob(os.path.join(BOX, '*.sealed.json')))
    if not files:
        print('우편함이 비었어요')
        return
    priv = serialization.load_pem_private_key(vault.load(PRIV, pw)['pem'].encode(), password=None)
    d = base64.b64decode
    n_etf = n_day = n_ai = 0
    for p in files:
        env = json.load(open(p))
        try:
            key = priv.decrypt(d(env['ek']), OAEP)
            obj = json.loads(gzip.decompress(AESGCM(key).decrypt(d(env['iv']), d(env['ct']), None)))
        except Exception as ex:   # 다른 공개키로 봉인했거나 깨진 파일 → 지우고 넘어감(내용은 찍지 않음)
            print('우편함 파일을 못 열었어요:', os.path.basename(p), type(ex).__name__)
            os.remove(p)
            continue
        if isinstance(obj.get('ai'), dict):   # 웹앱 'AI 설정' 창에서 온 키·모델(키는 찍지 않는다)
            c = AI.save_config(pw, obj['ai'])
            print('AI 설정 받음: 모델', c.get('model'), '/ 키', '있음' if c.get('key') else '없음', '/ 꺼짐' if c.get('off') else '/ 켜짐')
            n_ai += 1
            os.remove(p)
            continue
        for code, e in (obj.get('etfs') or {}).items():
            hp = os.path.join(ROOT, 'data', 'hist', code + '.json')
            h = vault.load(hp, pw, None) or {'code': code, 'days': {}, 'names': {}, 'isin': {}, 'empty': [], 'first': None}
            h['house'] = obj.get('house') or h.get('house')
            for k, n in (e.get('names') or {}).items():
                if n:
                    h['names'][norm_key(k)] = n
            rep = set(obj.get('replace') or [])   # 원천을 바꾼 날(예: WiseReport → 운용사 홈페이지)은 덮어쓴다(12/3 RISE, 전략실)
            for day, rows in (e.get('days') or {}).items():
                if day in h['days'] and day not in rep:
                    continue
                h['days'][day] = [[norm_key(k), q, w, v] for k, q, w, v in rows]
                n_day += 1
            if h['days']:
                h['first'] = min(h['days'])
            vault.save(hp, h, pw)
            n_etf += 1
        os.remove(p)
    print('우편함 열기: 파일 %d, ETF %d, 새 날짜 %d, AI 설정 %d' % (len(files), n_etf, n_day, n_ai))
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as fh:
            if n_etf:
                fh.write('opened=true\n')
            if n_ai:
                fh.write('ai=true\n')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'keygen':
        keygen()
    elif cmd == 'seal':
        seal(sys.argv[2], sys.argv[3])
    elif cmd == 'open':
        open_box()
    else:
        sys.exit(__doc__)
