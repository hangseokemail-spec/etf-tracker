# 액티브 ETF 트래커 — 인수인계 문서

> **폐간 (2026-11-28)** — 선생님 결정(11/28 07:54): "액티브 etf는 없애자. 이거 폐간 하자. 예약 다 꺼줘. 그리고 이것이 반영된 모든 건 없애자. 지침에도 써주고" / 07:59: "이미 만들어둔 데이터 자체는 그냥 놔둬".
> - 깃허브 액션 8개 모두 끔(disabled_manually). Claude 예약 없음. 웹앱(`docs/index.html`)은 폐간 안내 한 장으로 바꿨고, 한국 서버 수집기(`server/`)는 설치 전이라 지웠다.
> - 가판대 카드·표지·지침에서 뺐고, Seoks 통합(core/STATUS.md 폐간, 신선도 감시 줄 뺌). PLAN·카드·브리지·주문서의 etf는 지휘 본부 몫으로 넘김.
> - **데이터는 지우지 않는다**: `data/`·`docs/data.json`·`docs/days/`(잠김), BigQuery `etf_tracker`, 구글 드라이브 자료·인수인계서는 그대로 둔다.
> - 선생님이 다시 시작하라고 하기 전에는 액션을 켜거나 앱을 되살리지 않는다.
> - **예외 하나 — O-etf-2(2026-11-29 선생님: "매일 액티브 etf의 변화는 추적 … 총평에 언급은 하자. 미국 주식 기준으로만")**: `pipeline/us_changes.py`가 기존 수집 코드로 주식형 액티브 ETF의 **미국 주식** 보유 변화만 계산해 비공개 원장 seoks-ledger `snap/etf/us_changes/<발행일>.json`(일간지 04:40이 읽음)·`us_hold/state.json`에 쓴다. 돌리는 곳은 허브 서버 실행기 작업 `etf-us-changes`(평일 20:10·화~토 03:30, 비밀값 없음) — 깃허브 액션·화면·BigQuery는 그대로 꺼 둔다. 결과는 공개 저장소에 두지 않는다. 지우지 말 것.
> - **범위 고침(2026-11-30 선생님 06:34 "이 셋도 넣어줘. 보유 비중 중 미국 주식 비중이 50% 이상이면 넣어줘")**: `us_related`가 이름에 '미국' 또는 미국 비중 **50% 이상**(예전 40%), 그리고 `FORCE_US`의 KoAct 셋(글로벌AI메모리반도체·글로벌K컬처밸류체인·광통신&위성네트워크 — 해외로 다뤄 미국 종목만). 결과는 허브 `core/etf/board.py`가 Seok's Bridge 'Active ETF' 탭(Street MP 자리, 11/30)으로 보여 준다.
> - **그날 보유로(O-etf-3, 2026-12-02 선생님 12/1 21:30 "적용 날짜가 왜 오늘이 아니지")**: `us_changes.py`는 서버(서울)에서 돌아 모든 집(TIME·ACE·KODEX·KoAct·TIGER·RISE·KIWOOM)의 그날 홈페이지 PDF를 받고, 대응표에 없는 TIGER·KIWOOM·KoAct도 이름 머리로 찾는다(KODEX·KoAct 엑셀은 서버 venv의 xlrd — 허브 `core/runner/requirements.txt`). 홈페이지 원천이 없는 SOL·PLUS·HANARO·에셋플러스·마이티와 실패한 ETF만 WiseReport(하루 늦음 → 결과 `late`·행마다 `late`). 비교는 ETF마다 바로 앞 한국 거래일(허브 `core/calendar.json`) 보유와만 — 빠졌거나·원천이 바뀌었거나(홈페이지↔WiseReport, 같은 보유도 다르게 나와 거짓 변화)·새 보유 없이 같은 보유일이 이미 앞 호에 실렸으면 `nocmp`(까닭 `why`, state `rep`), 규칙을 고친 뒤엔 `--recompute`로 수집 없이 다시 계산, 사흘 넘게 안 들어온 ETF는 state에서 뺌(`dropped`). 결과 머리 `headline`·`counts`·`etf_dates`·`site_probe`. 회차: 평일 20:10 본판, 21:40·03:30은 `--if-late`(늦은 ETF가 있을 때만 다시).
> - **집 더함(O-etf-4, 2026-12-02 선생님 "앞으로는 100%가 항상 되면 좋겠어")**: `sources.py`에 신한 SOL(soletf.com `/api/fund/pdfList` — WORK_DT로 날짜 확인, 펀드코드는 `SOL_FUND`·검색 API)·NH-Amundi HANARO(hanaroetf.com 펀드 페이지 maxBaseDate + `get-fund-holdings-list`)·에셋플러스(assetplus.co.kr `/data/etf/ETF_PDF_<이름>.txt`, 그날 하나만)를 더했다(`registry.py` SOL·HANARO·ASSETPLUS). 남은 집: PLUS(한화, plusetf.co.kr `/api/v1/product/pdf/list`)도 더함(21:30). 마이티(DB, db-asset.com 펀드 페이지 'PDF' xlsx)도 더함(21:45), RISE는 서버에서 kbam.co.kr 시간 초과, KIWOOM은 서버 파이썬이 중간 인증서 빠진 사슬을 못 열어(검증 실패) 그때만 보통 크롬(playwright, 검증 그대로 — 크롬은 AIA로 중간 인증서를 받음)으로 같은 주소를 연다(`sources._browser_post`). 인증서 검증을 끄거나 막힌 곳을 돌아가는 방식은 쓰지 않는다 — RISE(kbam.co.kr·riseetf.co.kr)는 서버에서 크롬으로도 시간 초과라 WiseReport 그대로. KRX 정보데이터시스템은 위 2절대로 자동 수집하지 않는다.
> - **집 컴퓨터 원천 — RISE(O-etf-5, 2026-12-03 선생님 04:05 결정 ① "매일 자동")**: 서버(서울 AWS)에서 kbam.co.kr·riseetf.co.kr가 모두 시간 초과라 RISE 2개(0176E0 = kbam 펀드 44K3, 495940 = 44H6)는 **석스님 컴퓨터**가 받는다. 매일 19:4x 컴퓨터 예약(전략실이 만듦)이 내장 브라우저로 kbam API `kbam.co.kr/api/products/etfs/{44K3|44H6}/holdings?base_dt=<그날 YYYYMMDD>`를 읽어 → 원본 형식 `{"house":"RISE","etfs":{"<코드>":{"days":{"YYYYMMDD":[[키, CU당수량, 비중%, 평가금액]]},"names":{키:이름}}}}`(봉인·replace 없음) → **비공개 원장 seoks-ledger `snap/etf/home/RISE-<YYYYMMDD>.json`** 에 푸시. 20:10 서버 `us_changes.py`가 RISE 홈페이지를 먼저 시도하고, 실패하면 조용히 이 파일을 홈페이지 원천(src=site)으로 쓴다(site_probe '집 컴퓨터 N행'). 20:10보다 늦게 올라오면 21:40 예비 회차(`--if-late`)가 줍는다. 공개 저장소(etf-tracker `data/inbox`)로 봉인해 올리는 길은 우편함 액션이 폐간으로 꺼져 있고 서버가 열 수 없어 판에 닿지 않는다 — 쓰지 않는다. 같은 날을 홈페이지 원천으로 이미 받았으면 다시 돌 때 WiseReport로 덮지 않는다(`update_state`). 원천이 바뀐 첫날 '비교 못 함'은 `--prev-date <앞 거래일>`로 앞날을 홈페이지 값으로 바꿔 푼다(날짜 지정이 안 되는 에셋플러스·마이티는 저절로 건너뜀).
> - **다음 길(2026-12-28)**: 홈페이지와 집 파일에 그날 표가 없으면 ETFro(etfro.com, KG제로인, 최근 거래일만)에서 받고, 그래도 없으면 WiseReport. HANARO는 홈페이지 robots.txt가 API를 막아 처음부터 ETFro로 받는다. 이름만 있는 표에서 상장이나 주식 종류가 잘못 맞는 줄은 `pipeline/listing_fix.json`으로 바로잡는다.
> - **원천 한 장(O-etf-새원천정리, 2026-12-03)**: Active ETF 판이 쓰는 원천(그날 보유·RISE 집 컴퓨터·키움 괴리율·공공데이터 설정·환매·토스 수익률)과 서버 작업·파일은 허브 `core/etf/README.md` '원천 한 장' 표가 원본이다. 이 저장소는 원천을 새로 부르지 않는다.
> **자료 지도(2026-12-03 지휘 본부 O-hq-자료지도)**: 새 기능·새 분석을 만들 때는 먼저 허브 `core/data/CATALOG.md`(자료 지도)를 본다 — 이미 있는 자료(키움 NAV·괴리율·국내 ETF 전체시세·공공데이터 증권상품시세·국내 일봉 등)는 다시 모으지 않고 풀에서 읽는다. 없는 자료가 필요하면 전략실에 원천 요청(허브 `core/signal/hq/inbox/`).
> - **새로 상장한 액티브 ETF(O-etf-신규편입, 2026-12-08 선생님 "새로 나오면 그것도 바로 편입하여 분석")**: `pipeline/newcomers.py`가 us_changes 수집 때 네이버 액티브 주식형 전체를 원장 `snap/etf/universe/seen.json`과 대조(첫 실행 목록은 씨앗), 신규마다 상태(편입·보유 대기·제외+까닭)·원천을 매기고 결과 json `newcomers`. 새 ACE는 펀드 목록 API(`ace_catalog`)로 펀드코드를 찾는다(TIGER·KIWOOM·SOL·KoAct와 같이 대응표 불필요). 판·화면·hq 편지는 허브 `core/etf/README.md` 끝 절.
> - 아래는 폐간 전 기록이다.


이 앱은 Seoks 통합 계획(https://github.com/hangseokemail-spec/hangseokemail-spec.github.io/blob/main/core/PLAN.md)을 따른다. 원천 수집·휴장일·종목 이름표는 core/에서 읽고, 계약(5절)을 바꿀 때는 STATUS.md에 먼저 적는다.

이 저장소를 처음 붙인 Claude가 이 문서 하나로 이어서 일할 수 있게 정리했다(2026-11-25, 11-26 고침).
**모든 대화·보고·커밋 메시지는 한국어로만 쓴다.**

## 1. 무엇을 하는 앱인가
- **미국 상황 추적용.** 국내 상장 액티브 ETF 중 **미국 주식과 연관된 주식형**만 모은다(2026-11-25 선생님 지시: "미국 주식과 연관된 액티브 etf만… 국내 주식만 들어 있는건 빼줘… 미국 상황 트래킹 용이야"). 기준: 이름에 '미국'이 있거나 자산 중 미국 비중 40% 이상. 국내 주식 위주·중국/인도/일본 등 다른 나라 위주·채권·혼합·TDF·원자재는 뺀다. 비교 기준은 QQQ·SPY만.
- 목적은 운용역(펀드매니저)들의 생각과 그 변화를 읽는 것이다. 운용사별 뷰, 운용사들의 공통점, 함께 사고파는 종목, 뷰의 변화를 본다.
- 사용자(선생님) 지시 요약:
  - **총평은 뺐다**(2026-11-26 선생님 지시: "이거 총평을 빼자. 첫페이지엔 성과만 나와도 됨. 나머지는 그대로 유지하고.. 오늘 발행된거부터 없애주고"). 협의체 예약 `trig_01RanUL2TZiZFeb5FrpppuHz`는 꺼 두었고, 사이트에 총평 자리가 없다. BigQuery `commentary` 표의 지난 행(11/24·11/25 기준)은 기록으로 남아 있다. 다시 만들라는 말이 없으면 총평을 되살리지 않는다.
  - 첫 페이지(탭 이름 '성과')는 **성과표만** 둔다(1일·1주·1달·3달·올해·1년·3년·5년, QQQ·SPY 함께).
  - **지난 기록 다시 보기**(2026-11-26 지시: "운용사별 뷰는 달력 표기 해주고 지난 것도 볼 수 있게 해줘. 이건 db에 기록해놓고 지난일 거 찾아볼 수 있게.. 다른 탭들도 지난 기록을 다시 볼 수 있게"): 탭 아래 '기준일' 달력에서 보유 기록이 있는 날을 고르면 모든 탭이 그날 자료로 다시 계산된다(아래 3절 `docs/days`). 운용사별 뷰는 날마다 BigQuery `house_view` 표에도 남긴다.
  - 기간을 고르고 'QQQ/SPY를 이긴 ETF만'을 켜면 뒤 화면 전부가 그 ETF들만으로 계산된다("시장에 진 ETF의 변화를 트래킹 해야 할 이유는 없으니").
  - 운용사별 뷰는 카드로 보여 준다(집중 분야 요약). 누르면 세부가 열린다.
  - **AI 해석은 선생님 Claude API 키로**(2026-11-27 지시: "새로 나온 etf 분류나 운용사별 뷰 카드에 들어갈 요약문 작성은 api키 줄께… 쉽게 넣을 수 있게 옵션 창 만들어주고 모델 선택할 수 있게 해줘"). **이 기기 브라우저에서 바로** 돈다(11/27 선생님: "깃허브 창 열지 말고 설정에 쓰면 끝나게 해줘" → 브라우저 방식 선택). 아래 12절.
  - 사용자 일은 꼭 필요할 때만 부른다("너가 할 수 있는 것까지 하고 내가 해야만 하는 곳에만 불러줘").
- 웹앱: https://hangseokemail-spec.github.io/etf-tracker/ (비밀번호 잠금)

## 2. 꼭 지킬 것
- **비밀번호·키를 대화·로그·커밋에 쓰지 않는다.** 시크릿 값 입력은 사용자가 깃허브 화면에서 직접 한다(Claude는 이름 칸만 채워 준다).
- 공개 저장소라서 데이터는 전부 `pipeline/vault.py`로 잠가서 둔다(PBKDF2 31만 회 → AES-256-GCM, gzip JSON). 액션 로그에는 **개수만** 찍는다.
- 한투 API는 **조회 API만** 쓴다(주문 API 금지). 개인 용도 약관이라 데이터를 공개하지 않는다.
- 네이버·WiseReport는 낮은 빈도로만 부른다(0.45초 간격, 하루 몇 번).
- 다음 원천은 자동 수집하지 않는다.
  - KRX 정보데이터시스템: 약관상 자동 수집 금지.
  - ETF CHECK: 무단 DB화 금지 고지 → 눈으로 대조만 한다.
  - FunETF: 자동 접근을 403으로 막는다(12/28 밤 잠시 다음 길에 넣었다가 뺌).
  - 운용사 사이트가 막으면 우회하지 않는다.
- `gha-creds-*.json`(구글 인증 임시 파일)은 절대 커밋하지 않는다(.gitignore에 있음).
- 올리기 전에 `git pull --rebase`. 커밋 끝에는 대화가 정한 attribution 줄을 붙인다.
- **그림은 힉스필드(Higgsfield 연결)로 만든다**(2026-11-27 선생님: "앞으로 그림이 필요한 곳에는 힉스필드 쓰자, 당연히 그래프, 도표 등 정확성을 요구하는 건 원래대로"). 표지·삽화·아이콘처럼 분위기를 내는 그림만 해당한다. 그래프·도표·지도·차트·숫자가 들어간 그림은 지금처럼 코드(SVG·HTML)로 정확하게 그린다. 힉스필드는 크레딧을 쓰므로 만들기 전에 비용을 알리고 선생님 동의를 받는다. 종목·운용사 이름 같은 잠긴 내용은 그림 프롬프트에 넣지 않는다.

## 3. 파일
| 파일 | 하는 일 |
|---|---|
| `pipeline/collect_active_etf.py` | 네이버 목록에서 미국 관련 주식형 액티브만 고름(`us_related`: 이름에 '미국' 또는 미국 비중 40%↑, 채권·혼합·TDF·원자재 제외). WiseReport에서 CU당 구성종목을 받음. 한투 미국 종목 마스터로 티커를 맞춤(국내 종목이 섞여 있으면 6자리 코드로) |
| `pipeline/run_actions.py` | 매일 흐름 전체(아래 4절). `--publish`면 수집 없이 사이트 묶음만 다시, `--snapshots`면 `data/daily`의 모든 수집일로 날짜별 조각·`house_view`를 다시 만든 뒤 묶음까지 |
| `pipeline/kis.py` | 한투 API 조회 묶음. ETF 시세(CU·상장좌수·NAV), 국내 일봉(수정종가), 해외 일봉·상세, 권리 |
| `pipeline/returns.py` | 기간 수익률. 수정종가 누적 수익률이며 분배는 이미 반영돼 있어 따로 더하지 않음 |
| `pipeline/hist_merge.py` | 운용사 사이트 과거 보유 → 매매 기록(src=site) |
| `pipeline/backfill.py` · `sources.py` · `registry.py` | 운용사 사이트 날짜별 보유(PDF) 받기 |
| `pipeline/bq.py` | BigQuery 적재(`house_view` 포함) |
| `pipeline/vault.py` | 잠금. 열 때 `SITE_PASSWORD`로 먼저, 안 되면 `SITE_PASSWORD_OLD`로 |
| `pipeline/rekey.py` | 잠긴 파일 전부를 새 비밀번호로 다시 잠금 |
| `pipeline/site_check.py` | 사이트 점검. 액션 안에서 잠금을 풀고 표 줄 수·오류만 셈 |
| `pipeline/ai.py` | AI 해석(Claude API): 새 ETF 분류(`classify`→`apply_class`), 운용사 카드 요약(`summarize`). 12절 |
| `data/ai.json` · `data/ai_notes.json` | (잠김) AI 설정(키·모델) / AI 결과(분류·날짜별 운용사 요약·상태) |
| `pipeline/council_prompt.md` | (쓰지 않음) 예전 총평 협의체 지시문 사본 |
| `docs/days/<날짜>.json` | 잠긴 하루치 조각: 그날 ETF 목록·보유(0.05%↑)·그날 종가 기준 수익률·이름. 화면이 달력에서 고른 날을 열 때 읽는다. 매매·비중 추이는 최신 묶음을 그 날짜까지 잘라 쓴다. 하루 약 40KB |
| `docs/index.html` | 웹앱(한 파일). `docs/data.json`이 잠긴 최신 묶음(매매 120일치·비중 시계열·`meta.days` 날짜 목록 포함). **맨 끝의 석스 가판대 단추 한 줄(`home.js`)은 지우지 않는다**(2026-11-26 가판대 시장·투자 탭에 카드 등록. 다른 화면 안에 iframe으로 끼워 넣으면 단추는 저절로 안 뜬다) |
| `data/state.json` · `trades.json` · `series.json` · `prices.json` · `daily/*.json` · `hist/*.json` | 모두 잠긴 데이터 |

## 4. 자동 실행 (한국 시간)
| 시각 | 무엇 | 어디 |
|---|---|---|
| 월~금 19:07 | 운용사 사이트 과거 보유 이어 받기(새 날짜 + 남은 과거) | 액션 `과거 보유 백필` (backfill.yml, 200분 한도 → 22:30 안팎에 끝남, TIME·ACE·KODEX) |
| 월~금 16:46·17:46·18:16·18:46·19:46 | **그날 보유·그날 종가로 정리**(11/28 선생님: "그날 자료는 그날 바로 반영이 되야지. 늦어도 당일 오후 7시에는 반영된 자료, 종가 기준으로"). 수집 → 매매 추정 → 수익률 → BigQuery 적재(daily_brief·house_view 포함) → 하루치 조각(`docs/days`) → 사이트 묶음. 그날 보유는 **운용사 홈페이지 PDF**(TIME·ACE·KODEX — 러너에서 닿는 곳)에서, 나머지는 WiseReport(하루 늦음)로 채운다 | 액션 `매일 수집` (collect.yml, 80분 한도) |
| 화~토 06:46·07:16·08:16·09:16·10:46 | WiseReport가 전날 보유를 올리면(다음 날 아침 7~9시쯤) 하루 늦게 채웠던 ETF를 그날 자료로 바꿔 **그날을 다시 만든다**(그 전 수집일과 비교해 매매 다시 계산). 새 자료가 없으면 수익률만 | collect.yml |
| 손으로만 | 사이트 묶음과 모든 날짜별 조각·house_view 다시 만들기(`--snapshots`) | 액션 `사이트 다시 만들기` (publish.yml, `.github/triggers/publish` 푸시) |

- 총평 협의체 예약 `trig_01RanUL2TZiZFeb5FrpppuHz`(화~토 00:07)는 2026-11-26에 껐다. 다른 예약이 commentary 표를 읽고 있었다면 이제 새 행이 없다.
- 깃허브 정기 실행은 늦거나 빠질 수 있다(11/25 04:10분 실행이 안 돌아 손으로 돌림). 그래서 밤 수집을 두 번 건다. 11/26 아침 수집은 50분 한도에 걸려 취소됐다(로그가 안 찍혀 원인 불명) → 출력 즉시 찍기(PYTHONUNBUFFERED), 요청 재시도 줄임, 한도 80분. 같은 `repo-write` 묶음에서 기다리던 실행은 새 실행이 오면 취소된다.
- 11/26 밤에는 깃허브 정기 실행이 계정 전체에서 6~9시간 밀렸다(19:07 백필 → 04:29, 23:10 수집 → 07:57, 06:46 수집 → 12:49). 11/26 기준 자료는 11/27 09:25에야 들어왔다. 그중 07:57 실행은 보유 수집(`collect_active_etf.py`) 단계에서 응답 없이 78분 멈춰 한도로 취소됐다 → 이 단계는 20분 넘으면 끊고 한 번만 다시 한다(`run_actions.py`).
- 손으로 돌리는 법:
  - `.github/triggers/<collect|publish|backfill|check|rekey|probe-sites>` 파일에 시각을 써서 푸시한다. collect는 푸시로 돌리면 강제 수집이다.
  - 또는 REST로 `gh api -X POST repos/hangseokemail-spec/etf-tracker/actions/workflows/collect.yml/dispatches -f ref=main -f 'inputs[force]=false'`.
  - 결과 확인은 `gh run list` / `gh run view <id> --log`(GraphQL은 막혀 있고 REST는 됨).
- 옛 Claude 예약 `trig_01SE39TR1jsRkTwiuisZ7fBz`(드라이브 경유 BigQuery 옛 표 적재, 06:46·19:46)는 중복이라 2026-11-26 선생님 지시("겹치는거 꺼줘")로 껐다. 옛 표(etf_daily 등)는 더 이상 쌓이지 않는다.

## 5. 시크릿 (깃허브 저장소 설정 → Actions)
- `KIS_APP_KEY`, `KIS_APP_SECRET`(실전), `KIS_ENV`(없으면 실전)
- `SITE_PASSWORD_NEW` = 지금 사이트 비밀번호(2026-11-25 교체). `SITE_PASSWORD` = 예전 비밀번호이며 예전 파일을 여는 데만 쓴다.
- 워크플로는 `SITE_PASSWORD: secrets.SITE_PASSWORD_NEW || secrets.SITE_PASSWORD`, `SITE_PASSWORD_OLD: secrets.SITE_PASSWORD`를 쓴다.
- **비밀번호를 다시 바꿀 때:**
  1. 사용자가 새 값을 `SITE_PASSWORD_NEW`에 넣는다(예전 값은 `SITE_PASSWORD`로 옮겨 두면 가장 깔끔함).
  2. `.github/triggers/rekey`를 푸시해 다시 잠근다.
  3. `check`로 확인한다.

## 6. BigQuery
- 프로젝트 `active-etf-tracker-515711`(번호 864756867915), 데이터세트 `etf_tracker`, 위치 US.
- 키 없는 연결(WIF): 풀 `github`, 공급자 `etf-tracker`(조건 `assertion.repository=='hangseokemail-spec/etf-tracker'`), 서비스 계정 `etf-loader@active-etf-tracker-515711.iam.gserviceaccount.com`(bigquery.dataEditor·jobUser). **저장소 이름이 바뀌면 공급자 조건을 고쳐야 한다.**
- 표:

| 표 | 내용 |
|---|---|
| `etf_master` | 매일 교체 |
| `holdings` | 날짜별 보유 비중·보유액(억) |
| `trades` | 전체 교체. 매일 수집 추정 + 운용사 사이트 과거 |
| `returns` | 기준일별 1D~5Y, 벤치마크는 label 칸 |
| `daily_brief` | 하루 요약 재료 JSON(예전 협의체 재료, 계속 적재) |
| `house_view` | 운용사별 뷰, 날짜마다 운용사 한 줄. date, house, brand, n_etf, aum_eok, focus(이름 속 테마 + 상위 3종목 자동 요약), top(상위 10종목 [티커,이름,비중] JSON), buys·sells(그날 순매수·순매도 [티커,이름,억] JSON), etfs([코드,이름,순자산억] JSON). '주식' 전략만, 비중 = 순자산 가중 평균 |
| `commentary` | (멈춤) 예전 총평. 11/24·11/25 기준 행만 있다 |

| `ai_house` | AI 운용사 카드 요약. date, kind='house', key=운용사, model, text, made_at |
| `ai_class` | AI ETF 분류(통째로 교체). etf_code, strategy, rule(규칙 분류), themes(JSON), us, why, model, at |

- 옛 표 `etf_daily`, `fact_pdf_daily`, `dim_security`, `etf_tags`, `trades_daily`는 첫날 수동 적재분이다.

## 7. 데이터 원천
- **네이버:** 목록 `finance.naver.com/api/sise/etfItemList.nhn`(cp949). 메타 `m.stock.naver.com/api/stock/{코드}/etfAnalysis`.
- **WiseReport:** `navercomp.wisereport.co.kr/v2/ETF/index.aspx?cmp_cd=`의 `CU_data`(현재만). 운용사 사이트보다 1~2일 늦다.
- **한투 종목 마스터:** `new.real.download.dws.co.kr/common/master/`(nas/nys/ams, kospi/kosdaq).
- **운용사 사이트 날짜별 PDF:**
  - TIME: `timeetf.co.kr/m11_view.php?idx=&pdfDate=YYYY-MM-DD`
  - ACE: `papi.aceetf.co.kr/api/funds/{펀드코드}/pdf?std_dt=` (목록 `/api/funds?size=500` 의 data[].stockCd=ISIN)
  - KODEX: `m.samsungfund.com/excel_pdf.do?fId=&gijunYMD=` (xls, 비중은 비율, 429 잘 뜸 → 2.5초 간격)
  - KoAct: `www.samsungactive.co.kr/excel_pdf.do`
  - TIGER: `investments.miraeasset.com/.../pdfListAjax.ajax` (ksdFund=ISIN, fixDate)
  - RISE: `kbam.co.kr/api/products/etfs/{fund_cd}/holdings?base_dt=`
  - KIWOOM: `kiwoometf.com/service/etf/KO02010200MAjax4` (schGubun1=코드, startDate)
  - **TIGER·KoAct·RISE·KIWOOM은 깃허브 러너(해외 IP)를 막는다** → 지금은 TIME·ACE·KODEX만 과거를 받는다.
  - 1Q·에셋플러스는 현재 보유만 있고, PLUS·HANARO·SOL·마이티는 날짜별 보유를 못 찾았다.
- **수익률:** 한투 국내 일봉 수정종가.
  - 벤치마크는 국내 상장 추종 ETF다: QQQ=133690, SPY=360750. (069500 KODEX 200 시세는 한국 거래일 달력용으로만 받는다.)
  - 11/24 ETF CHECK와 대조해 같음을 확인했다(TIME 미국나스닥100액티브 1주 −1.92·1달 −15.01·3달 −22.20).

## 8. 계산 규칙
- 매매 = **1좌당 보유 수량 변화**(설정·환매에 흔들리지 않음). 신규 편입·완전 편출·확대·축소. 매일 수집은 ±0.5%, 사이트 과거는 ±2% 기준.
- CU 좌수가 바뀐 날은 공통 종목 수량비 중앙값(1±15% 밖)으로 보정한다.
- 수량 ±30% 이상인데 비중 변화가 ±12% 미만이면 분할 의심(CA?)으로 보고 금액은 0이다.
- 금액 = 수량 변화/CU × 상장좌수 × 가격. 국내 종목은 비중 × 순자산으로 어림한다.
- 운용사·합의·지도·house_view는 '주식' 전략 ETF만 쓴다(커버드콜·옵션·재간접 제외). 비중 0.05% 이상만.
- 운용사 비중 = 운용사 ETF들을 순자산으로 가중 평균한 비중(공통점 지도 칸의 숫자).

## 9. 다른 앱에 끼워 넣기 (Seoks 증시현황판 등)
- 같은 주소 안(hangseokemail-spec.github.io)이면 iframe으로 넣는다: `/etf-tracker/?embed=1&theme=seoks`
  - `embed=1`: 큰 제목을 숨기고 여백을 줄인다. 화면이 바뀔 때마다 부모 창에 `{type:'etf-tracker:height', height}`를 postMessage로 보낸다. 부모는 `e.origin === location.origin`을 확인하고 iframe 높이를 맞춘다.
  - `theme=seoks`: Seoks 남색·금색 색으로 바꾼다.
- 잠금은 iframe 안에서 그대로 동작한다. '이 기기에서 기억하기'는 같은 출처 localStorage `etf-tracker-pw`에 저장된다.
- 끼워 넣는 쪽은 이 저장소를 **읽기만** 하고 데이터·비밀번호를 복사하지 않는다. 수집은 계속 이 저장소에서 돈다.

## 10. 남은 일
- 달력에 나오는 날은 매일 수집이 시작된 2026-11-23부터다. 운용사 사이트 과거 보유(TIME·ACE·KODEX·KoAct)로 그 앞 날짜의 조각을 만들 수는 있지만 일부 운용사만 들어가 비교가 기울어 지금은 안 만든다. 하려면 사용자와 상의.
- TIGER·KoAct·RISE·KIWOOM 과거 보유: 한국 IP에서 돌려야 한다(예: 사용자 PC의 자체 실행기). 사용자와 상의.
- KODEX 국내 액티브 fId 찾기(지금 20개 중 9개만 앎).
- 규칙성·패턴 변화·변곡점 로직(사용자와 합의한 계획):
  - 회전율·집중도 60일 기준선과 2σ
  - KIS 업종으로 섹터 이동 거리
  - CUSUM 변곡점
  - 합의 형성·붕괴
  - 운용사 매집→축소 반전
  - 현금·노출 전환
  - 매수 종목 적중률·선행성(KIS 미국 일봉), 역행
  - → BigQuery 뷰 + 화면
- (11/26 고침) 장중에 돈 수집이 오늘 봉(지금 가격)을 종가로 쓰던 것을 막았다: 15:40 전에는 어제 종가까지만.
- 운용사 사이트와 WiseReport의 '기준일' 차이(하루) 맞추기.

## 10-1. 보유 자료의 날짜 (11/28)
- 보유 원천이 둘이다. ① **운용사 홈페이지 PDF**(그날 날짜, 장 마감 뒤 올라옴) — `collect_active_etf.py --date D`가 `site_grid`로 먼저 받는다. `SITE_HOUSES`(기본 TIME·ACE·KODEX, 러너에서 닿는 곳). 티커를 주므로 티커로 먼저 맞추고, 비중은 운용사가 준 값을 쓴다. ② **WiseReport** — 하루 늦다(11/28 확인: ACE 사이트 11/26 수량 = WiseReport TRD_DT 11/26 수량, WiseReport는 다음 날 아침에 올림).
- 그래서 한 기준일 안에 ETF마다 보유 날짜가 다를 수 있다. ETF마다 `source_date`·`holdings_src`(site/wisereport)를 남기고, 화면 머리줄과 ETF 상세 '보유 기준일'에 보인다. 기준일 D = 가장 늦은 날짜.
- 매매: 하루 늦은 ETF는 그날 매매 0건이다가, 다음 날 아침 WiseReport가 D를 내면 `refresh`로 D를 다시 만들어(직전 수집일과 비교) 그 ETF의 매매도 D 날짜로 잡힌다.
- 받을 날 `target_day()`: 평일 16시가 지나면 오늘, 아니면 직전 평일. 휴장일이면 홈페이지에 그날 자료가 없어 WiseReport로 넘어간다.
- **한국 서버 수집기**(11/28 선생님: "구구탑 서버로 하자"): TIGER·KoAct·RISE·KIWOOM(25개)은 깃허브 러너(해외 IP)를 막는다 → 구구탑 게임 서버(AWS 서울, 3.34.169.45)에서 `server/kr_collect.py`가 평일 16:30~20:30 KST에 10분마다 그날 PDF를 받아 우편함 공개키로 봉인해 `data/inbox/kr-<날짜>-<시각>.sealed.json`으로 올린다(깃허브 REST, 저장소 쓰기 토큰은 서버 `~/etf-collector/token`에만, chmod 600). 우편함 액션이 `data/hist/<코드>.json`에 합치고 `run_actions.py`를 돌린다 → `collect_active_etf.site_grid`가 러너가 못 닿는 집은 hist의 그날 자료를 쓰고, 이미 그날을 만든 뒤 도착하면 `refresh`로 그날을 다시 만든다(`kr_has`).
  - 서버에는 사이트 비밀번호·한투 키가 없다(공개키·토큰만). 돌 때마다 저장소의 최신 `kr_collect.py`·`sources.py`·`registry.py`·`inbox_pub.pem`을 받아 쓰므로 고쳐도 서버에 다시 들어갈 필요가 없다. 설치: `server/install.sh`(서버 터미널에서 `curl -fsSL https://raw.githubusercontent.com/hangseokemail-spec/etf-tracker/main/server/install.sh | bash`). 기록은 서버 `~/etf-collector/log.txt`.
  - 1Q·PLUS·HANARO·SOL·에셋플러스·마이티 등(약 8개)은 날짜별 PDF를 아직 못 찾았다(남은 일).

## 11. 밖에서 모은 자료 들여오기(우편함)
- 깃허브 러너가 막힌 사이트(KoAct 등)는 사용자 PC 브라우저(한국 IP)에서 천천히 받는다. KoAct는 `www.samsungactive.co.kr/api/v1/product/etf-pdf/{fId}.do?gijunYMD=YYYY.MM.DD`(JSON, 휴일이면 직전 거래일을 돌려줌)를 쓰고, ETF 목록은 `/api/v1/product/etf.do?pageNo=` 의 etfs[].stkTicker·fId·listD에서 얻는다.
- 이 사이트는 빠르면 429(접속 제한 화면)를 준다. 그러면 멈추고 15분 쉰 뒤 4초에 1건으로 이어 간다. 확인 화면을 억지로 통과하지 않는다.
- 받은 자료는 브라우저 IndexedDB(`koact_hist`)에 쌓인다. 사용자가 허락한 경우에만 `koact_history.json`으로 다운로드 폴더에 저장하고, 기기 연결로 가져온다.
- 들여오기 순서:
  1. `python pipeline/inbox.py seal <파일> <이름>`으로 공개키 봉인한다(`pipeline/inbox_pub.pem`, 비밀번호 필요 없음).
  2. `data/inbox/`에 푸시한다.
  3. 액션 `우편함 열기`가 개인키(`data/inbox_key.json`, 사이트 비밀번호로 잠김)로 열어 `data/hist/<코드>.json`에 합치고, 매매·BigQuery·사이트를 갱신한다.

## 12. AI 해석 (2026-11-27)
- **지금 방식 = 이 기기 브라우저에서 바로**(선생님 선택: 깃허브 창 없이 설정에 쓰면 끝). 웹앱 머리 'AI 설정' 창에 키(sk-ant-…)·모델을 넣고 저장 → 짧은 연결 확인 → 이 기기 localStorage에 사이트 비밀번호로 잠가 저장(`etf-tracker-ai` 설정, `etf-tracker-ai-notes` 결과). 앱을 열 때 이 기기가 Claude API를 직접 부른다(`anthropic-dangerous-direct-browser-access`). 다른 기기는 그 기기에서 한 번 더 넣는다. 결과는 기기마다 따로이고 BigQuery에는 안 남는다.
- **무엇을**: ① 새 ETF 분류 — 이 기기에 분류 기록이 없는 ETF만 한 번(25개씩): 전략·테마 1~3개·미국 관련·근거 한 줄. 화면 반영은 '주식 → 커버드콜·재간접'만(계산에서 뺌, 규칙 값은 `rule`로 표시). 반대 방향은 'AI 판단'으로 표시만 한다(그 ETF 보유가 묶음에 없어서). ② 운용사 카드 요약 — 보는 기준일마다 한 번, 그날 '주식' 전략 전체 기준 1~2문장 한다체. 'AI 설정 → 오늘 요약 다시 쓰기'로 다시 쓴다. 모델을 바꾸고 저장하면 오늘 요약을 새 모델로 다시 쓴다.
- **지킬 것**: 키는 이 기기 localStorage(사이트 비밀번호로 잠금)에만, 저장소·로그에 없다. AI에 보내는 것은 ETF·운용사 이름, 구성 종목 이름·비중, 그날 산·판 종목 이름뿐 — 한투 가격·금액·수익률은 보내지 않는다. 숫자는 주어진 비중만, 매수·매도 권유 금지(`SYS_HOUSE`). 프롬프트는 `docs/index.html`의 `SYS_CLASS`·`SYS_HOUSE`.
- **상태**: 'AI 설정' 창 위쪽 — 켜짐·모델·마지막 요약·분류한 수·이 기기 누적 토큰·오류(401 키, 404 모델 이름, 429 한도). 오류는 범위 줄 아래에도 한 줄 뜬다.
- **쉬고 있는 깃허브 쪽 길**: `pipeline/ai.py`·우편함 AI 설정(`inbox.py`의 `ai` 봉인 파일 → `data/ai.json`)·`run_actions.py --ai`·BigQuery `ai_house`·`ai_class`는 남겨 두었지만 `data/ai.json`이 없어서 돌지 않는다. 모든 기기·DB에 남기고 싶어지면 이 길을 켠다(선생님과 상의: 깃허브를 한 번은 거쳐야 함). 웹앱은 묶음의 `ai`(이 길의 결과)가 있으면 이 기기 결과가 없을 때 그것을 보여 준다.
