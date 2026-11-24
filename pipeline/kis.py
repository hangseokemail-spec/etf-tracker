"""한국투자증권 Open API — 조회(시세)만 쓴다. 주문 API는 부르지 않는다.

키는 깃허브 액션 시크릿(KIS_APP_KEY, KIS_APP_SECRET)에서만 읽고, 어디에도 출력하지 않는다.
실전 도메인 9443 포트 (모의투자면 KIS_ENV=vps).
"""
import json
import os
import time
import urllib.parse
import urllib.request

BASE = {'prod': 'https://openapi.koreainvestment.com:9443', 'vps': 'https://openapivts.koreainvestment.com:29443'}


class KIS:
    def __init__(self):
        self.key = (os.environ.get('KIS_APP_KEY') or '').strip()
        self.secret = (os.environ.get('KIS_APP_SECRET') or '').strip()
        self.env = 'vps' if (os.environ.get('KIS_ENV') or '').strip().lower() == 'vps' else 'prod'
        self.base = BASE[self.env]
        self.gap = 0.07 if self.env == 'prod' else 0.55   # 실전 초당 20건, 모의 초당 2건 아래로
        self.token, self.last, self.calls, self.errors = None, 0.0, 0, []

    @property
    def ok(self):
        return bool(self.key and self.secret)

    def auth(self):
        body = json.dumps({'grant_type': 'client_credentials', 'appkey': self.key, 'appsecret': self.secret}).encode()
        for attempt in range(4):   # 토큰 발급은 1분에 1번만 돼서, 막히면 1분 쉬고 다시
            try:
                req = urllib.request.Request(self.base + '/oauth2/tokenP', data=body, headers={'content-type': 'application/json'})
                self.token = json.load(urllib.request.urlopen(req, timeout=30))['access_token']
                return
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(65)

    def get(self, path, tr_id, params, tr_cont=''):
        if not self.token:
            self.auth()
        url = self.base + path + '?' + urllib.parse.urlencode(params)
        headers = {'content-type': 'application/json; charset=utf-8', 'authorization': 'Bearer ' + self.token,
                   'appkey': self.key, 'appsecret': self.secret, 'tr_id': tr_id, 'tr_cont': tr_cont, 'custtype': 'P'}
        for attempt in range(4):
            wait = self.gap - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            self.calls += 1
            try:
                d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30))
            except Exception as e:  # 네트워크 오류는 잠깐 쉬고 다시
                if attempt == 3:
                    self.errors.append('%s %s' % (tr_id, type(e).__name__))
                    return None
                time.sleep(1 + attempt)
                continue
            if str(d.get('rt_cd', '0')) != '0':
                if 'EGW00201' in str(d.get('msg_cd')):   # 초당 건수 초과
                    time.sleep(1.1)
                    continue
                self.errors.append('%s %s %s' % (tr_id, d.get('msg_cd'), d.get('msg1')))
                return None
            return d
        return None

    # 국내 ETF
    def etf_price(self, code):
        return self.get('/uapi/etfetn/v1/quotations/inquire-price', 'FHPST02400000',
                        {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code})

    def etf_components(self, code):
        return self.get('/uapi/etfetn/v1/quotations/inquire-component-stock-price', 'FHKST121600C0',
                        {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code, 'FID_COND_SCR_DIV_CODE': '11216'})

    def daily_chart(self, code, start, end):
        """국내 종목(ETF 포함) 일봉 — 한 번에 100일까지. 거래일 달력을 만들 때 쓴다."""
        return self.get('/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice', 'FHKST03010100',
                        {'FID_COND_MRKT_DIV_CODE': 'J', 'FID_INPUT_ISCD': code, 'FID_INPUT_DATE_1': start,
                         'FID_INPUT_DATE_2': end, 'FID_PERIOD_DIV_CODE': 'D', 'FID_ORG_ADJ_PRC': '0'})

    def dividend(self, code, start, end):
        """예탁원 배당일정(ETF 분배금 포함) — 기준일·1좌당 금액"""
        return self.get('/uapi/domestic-stock/v1/ksdinfo/dividend', 'HHKDB669102C0',
                        {'CTS': '', 'GB1': '0', 'F_DT': start, 'T_DT': end, 'SHT_CD': code, 'HIGH_GB': ''})

    # 해외 주식
    def us_daily(self, excd, symb, bymd=''):
        return self.get('/uapi/overseas-price/v1/quotations/dailyprice', 'HHDFS76240000',
                        {'AUTH': '', 'EXCD': excd, 'SYMB': symb, 'GUBN': '0', 'BYMD': bymd, 'MODP': '1'})

    def us_detail(self, excd, symb):
        return self.get('/uapi/overseas-price/v1/quotations/price-detail', 'HHDFS76200200',
                        {'AUTH': '', 'EXCD': excd, 'SYMB': symb})

    def us_rights(self, start, end, pdno=''):
        return self.get('/uapi/overseas-price/v1/quotations/period-rights', 'CTRGT011R',
                        {'RGHT_TYPE_CD': '%%', 'INQR_DVSN_CD': '02', 'INQR_STRT_DT': start, 'INQR_END_DT': end,
                         'PDNO': pdno, 'PRDT_TYPE_CD': '', 'CTX_AREA_NK50': '', 'CTX_AREA_FK50': ''})


def num(x):
    try:
        return float(str(x).replace(',', ''))
    except (TypeError, ValueError):
        return None
