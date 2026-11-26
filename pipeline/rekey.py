"""잠긴 파일 전부를 새 비밀번호로 다시 잠근다(내용은 그대로). 개수만 출력.

SITE_PASSWORD = 새 비밀번호, SITE_PASSWORD_OLD = 예전 비밀번호.
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import vault  # noqa: E402

new = os.environ.get('SITE_PASSWORD') or ''
old = os.environ.get('SITE_PASSWORD_OLD') or ''
if not new or new == old:
    sys.exit('새 비밀번호 시크릿(SITE_PASSWORD_NEW)이 아직 없어요.')
files = [os.path.join(ROOT, 'docs', 'data.json')] + glob.glob(os.path.join(ROOT, 'docs', 'days', '*.json')) + glob.glob(os.path.join(ROOT, 'data', '**', '*.json'), recursive=True)
done = same = skip = 0
for p in files:
    try:
        env = json.load(open(p, encoding='utf-8'))
    except Exception:
        skip += 1
        continue
    if not (isinstance(env, dict) and env.get('v') == 1 and 'ct' in env):
        skip += 1   # 잠기지 않은 파일(달력 등)
        continue
    try:
        vault.unseal(env, new)
        same += 1   # 이미 새 비밀번호
        continue
    except Exception:
        pass
    obj = vault.unseal(env, old)
    vault.save(p, obj, new)
    vault.load(p, new)   # 새 비밀번호로 열리는지 확인
    done += 1
print('다시 잠근 파일 %d, 이미 새 비밀번호 %d, 잠기지 않은 파일 %d' % (done, same, skip))
