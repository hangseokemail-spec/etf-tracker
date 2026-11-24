"""비밀번호로 잠그는 JSON 금고 (깃허브는 공개 저장소라 데이터는 모두 잠가서 둔다).

형식: {"v":1,"iter":N,"salt":b64,"iv":b64,"ct":b64}
  키 = PBKDF2-HMAC-SHA256(비밀번호, salt, N회) → AES-256-GCM
  평문 = gzip(JSON)
브라우저(site/index.html)는 WebCrypto + DecompressionStream 으로 같은 방식으로 연다.
"""
import base64
import gzip
import json
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ITER = 310000


def _key(pw, salt, it):
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=it).derive(pw.encode('utf-8'))


def seal(obj, pw):
    salt, iv = os.urandom(16), os.urandom(12)
    raw = gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), mtime=0)
    ct = AESGCM(_key(pw, salt, ITER)).encrypt(iv, raw, None)
    b = lambda x: base64.b64encode(x).decode('ascii')
    return {'v': 1, 'iter': ITER, 'salt': b(salt), 'iv': b(iv), 'ct': b(ct)}


def unseal(env, pw):
    d = base64.b64decode
    raw = AESGCM(_key(pw, d(env['salt']), env['iter'])).decrypt(d(env['iv']), d(env['ct']), None)
    return json.loads(gzip.decompress(raw))


def save(path, obj, pw):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(seal(obj, pw), f)


def load(path, pw, default=None):
    """지금 비밀번호로 열고, 안 열리면 예전 비밀번호(SITE_PASSWORD_OLD)로 연다(비밀번호를 바꾸는 사이).
    저장은 언제나 지금 비밀번호로 하므로, 한 번 저장되면 새 비밀번호로 바뀐다."""
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        env = json.load(f)
    try:
        return unseal(env, pw)
    except Exception:
        old = os.environ.get('SITE_PASSWORD_OLD') or ''
        if old and old != pw:
            return unseal(env, old)
        raise
