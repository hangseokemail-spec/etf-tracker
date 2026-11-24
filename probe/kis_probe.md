# 한투 API 시험 결과

실행: 2026-11-24 22:02 (KST)

- 인증: 성공 (실전)

## 1. ETF 현재가 (FHPST02400000) — CU 좌수·상장좌수·NAV

| 코드 | CU 좌수 | 상장좌수 | 유통좌수 | NAV | 순자산총액 | 구성종목수 | LP보유율 |
|---|---|---|---|---|---|---|---|
| 426030 | 20000 | 56460000 | 56400000 | 34586.64 | 17963 | 46 | 0.00 |
| 0015B0 | 50000 | 35750000 | 35750000 | 13237.37 | 4341 | 47 | 0.00 |
| 0127P0 | 50000 | 61500000 | 61500000 | 9071.26 | 5167 | 119 | 0.00 |
| 483320 | 50000 | 11750000 | 11750000 | 16961.98 | 1693 | 22 | 0.00 |
| 441640 | 50000 | 142500000 | 142500000 | 11341.54 | 15736 | 34 | 0.00 |
| 0060H0 | 100000 | 33000000 | 33000000 | 11364.18 | 3622 | 1561 | 0.00 |

응답 필드: acml_vol, bstp_kor_isnm, crcd, dprt, dryy_hgpr_date, dryy_hgpr_vrss_prpr_rate, dryy_lwpr_date, dryy_lwpr_vrss_prpr_rate, etf_cnfg_issu_cnt, etf_crcl_ntas_ttam, etf_crcl_stcn, etf_cu_unit_scrt_cnt, etf_div_name, etf_dvdn_cycl, etf_frcr_crcl_ntas_ttam, etf_frcr_last_ntas_wrth_val, etf_frcr_ntas_ttam, etf_ntas_ttam, etf_rprs_bstp_kor_isnm, etf_trc_ert_mltp, etf_trgt_nmix_bstp_code, frgn_hldn_qty, frgn_hldn_qty_rate, frgn_limt_rate, frgn_oder_able_qty, lp_hldn_rate, lp_hldn_vol, lp_oder_able_cls_code, lstn_stcn, mbcr_name, mtrt_date, nav, nav_prdy_ctrt, nav_prdy_vrss, nav_prdy_vrss_sign, prdy_clpr_vrss_hgpr_rate, prdy_clpr_vrss_lwpr_rate, prdy_clpr_vrss_oprc_rate, prdy_ctrt, prdy_last_nav, prdy_vol, prdy_vrss, prdy_vrss_sign, shrg_type_code, stck_dryy_hgpr, stck_dryy_lwpr, stck_hgpr, stck_llam, stck_lstn_date, stck_lwpr, stck_mxpr, stck_oprc, stck_prdy_clpr, stck_prpr, stck_sdpr, stck_sspr, trc_errt, vi_cls_code

## 2. ETF 구성종목시세 (FHKST121600C0) — 해외 종목이 나오나

### 426030: output2 0행, output1 CU=20000 구성종목수=46

### 483320: output2 2행, output1 CU=50000 구성종목수=22
필드: acml_tr_pbmn, acml_vol, etf_cnfg_issu_avls, etf_cnfg_issu_rlim, etf_cu_unit_scrt_cnt, etf_vltn_amt, hts_avls, hts_kor_isnm, prdy_ctrt, prdy_vrss, prdy_vrss_sign, prdy_vrss_vol, stck_prpr, stck_shrn_iscd, tday_rsfl_rate, tr_pbmn_tnrt

| 코드 | 종목명 | 비중 | 평가금액 |
|---|---|---|---|
| 005930 | 삼성전자 | 77.91 | 58930000 |
| 009150 | 삼성전기 | 22.09 | 16338000 |

## 3. 해외주식 기간별시세 (HHDFS76240000) — 일별 종가

- NVDA: 100일치, 최근 20261124 157.3700, 20261123 165.0500, 20261120 125.5300
- BE: 100일치, 최근 20261124 159.5100, 20261123 168.1500, 20261120 142.3900
- LITE: 100일치, 최근 20261124 515.9444, 20261123 544.3800, 20261120 460.5400

## 4. 해외주식 현재가상세 (HHDFS76200200) — 업종·시총·PER

- NVDA: 업종 반도체 및 반도체장비 / 시총 3792858000000 / PER 19.89 / 상장주수 24100000000
- BE: 업종 기계 및 전기장비 / 시총 47160248070 / PER 98.77 / 상장주수 295657000
- LITE: 업종 통신장비 / 시총 46748594000 / PER 6.27 / 상장주수 90700000

## 5. 해외주식 기간별권리조회 (CTRGT011R) — 최근 60일 액면분할·병합

- 전체 100건, 액면분할·병합 0건

---
호출 18건, 오류 0건
