"""한국 거래일 달력 — 저장된 KODEX 200(069500) 일봉 날짜를 그대로 쓴다(공개 정보라 잠그지 않음)."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vault  # noqa: E402

store = vault.load(os.path.join(os.path.dirname(HERE), 'data', 'prices.json'), os.environ['SITE_PASSWORD'], {}) or {}
days = sorted((store.get('px') or {}).get('069500', {}))
json.dump(days, open(sys.argv[1], 'w'))
print('거래일', len(days), days[0] if days else None, '~', days[-1] if days else None)
