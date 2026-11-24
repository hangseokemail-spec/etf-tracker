# 미국 주식형 액티브 ETF 트래커

국내 상장 액티브 ETF 중 미국 주식에 투자하는 것들의 보유 종목(PDF)을 매일 모아, 운용사들이 무엇을 사고파는지 추적한다.

- `pipeline/collect_active_etf.py` — 국내·해외 주식형 액티브 ETF 구성종목 수집(네이버·WiseReport·한투 종목마스터)
- `pipeline/kis.py` — 한투 Open API(조회만): ETF CU 좌수·상장좌수·NAV, 해외주식 시세·권리
- `pipeline/run_actions.py` — 매일 수집 → 매매 추정 → 잠근 파일 저장 → 웹앱 자료
- `docs/` — 깃허브 페이지 웹앱 (자료는 비밀번호로 잠겨 있음)
- `.github/workflows/` — 매일 수집(화~토 06:46·19:46 KST), 한투 API 시험

데이터(`data/`, `docs/data.json`)는 모두 `SITE_PASSWORD`로 잠근 AES-GCM 파일이다. 키는 액션 시크릿에만 있다.
투자 권유가 아니다.
