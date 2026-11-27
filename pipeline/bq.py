"""BigQuery 적재·조회 (깃허브 액션에서만, 키 없는 연결 WIF).

google-github-actions/auth 가 GOOGLE_APPLICATION_CREDENTIALS 를 잡아 준다.
연결이 없으면 조용히 건너뛴다(사이트는 그대로 돈다).
"""
import datetime
import json
import os

PROJECT = 'active-etf-tracker-515711'
DATASET = 'etf_tracker'


def client():
    if not os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'):
        return None
    try:
        from google.cloud import bigquery
        return bigquery.Client(project=PROJECT)
    except Exception as e:   # 패키지·인증 문제
        print('BigQuery 연결 안 됨:', type(e).__name__)
        return None


def _schema(fields):
    from google.cloud import bigquery
    return [bigquery.SchemaField(n, t, mode='NULLABLE') for n, t in fields]


def replace_day(c, table, fields, rows, date_col, day):
    """그날 행을 지우고 다시 넣는다(재실행해도 중복 없음)."""
    from google.cloud import bigquery
    tid = '%s.%s.%s' % (PROJECT, DATASET, table)
    try:
        c.get_table(tid)
        c.query('DELETE FROM `%s` WHERE %s = @d' % (tid, date_col),
                job_config=bigquery.QueryJobConfig(query_parameters=[bigquery.ScalarQueryParameter('d', 'DATE', day)])).result()
    except Exception:
        pass   # 표가 없으면 적재가 만든다
    if not rows:
        return 0
    cfg = bigquery.LoadJobConfig(schema=_schema(fields), write_disposition='WRITE_APPEND',
                                 source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON)
    c.load_table_from_json(rows, tid, job_config=cfg).result()
    return len(rows)


def replace_all(c, table, fields, rows):
    from google.cloud import bigquery
    tid = '%s.%s.%s' % (PROJECT, DATASET, table)
    cfg = bigquery.LoadJobConfig(schema=_schema(fields), write_disposition='WRITE_TRUNCATE',
                                 source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON)
    c.load_table_from_json(rows, tid, job_config=cfg).result()
    return len(rows)


T_MASTER = [('asof', 'DATE'), ('etf_code', 'STRING'), ('etf_name', 'STRING'), ('brand', 'STRING'), ('house', 'STRING'),
            ('region', 'STRING'), ('strategy', 'STRING'), ('aum_eok', 'FLOAT'), ('listed', 'STRING'), ('fee_pct', 'FLOAT'),
            ('n_holdings', 'INTEGER')]
T_HOLD = [('date', 'DATE'), ('etf_code', 'STRING'), ('key', 'STRING'), ('name', 'STRING'), ('weight_pct', 'FLOAT'),
          ('eok', 'FLOAT')]
T_TRADE = [('date', 'DATE'), ('prev_date', 'DATE'), ('etf_code', 'STRING'), ('key', 'STRING'), ('name', 'STRING'),
           ('action', 'STRING'), ('q0', 'FLOAT'), ('q1', 'FLOAT'), ('w0', 'FLOAT'), ('w1', 'FLOAT'), ('krw', 'FLOAT')]
T_RET = [('asof', 'DATE'), ('code', 'STRING'), ('label', 'STRING'), ('r_1d', 'FLOAT'), ('r_1w', 'FLOAT'), ('r_1m', 'FLOAT'),
         ('r_3m', 'FLOAT'), ('r_ytd', 'FLOAT'), ('r_1y', 'FLOAT'), ('r_3y', 'FLOAT'), ('r_5y', 'FLOAT'), ('total_return', 'BOOLEAN')]
T_BRIEF = [('date', 'DATE'), ('made_at', 'TIMESTAMP'), ('pack', 'STRING')]
# 운용사별 뷰 — 날짜마다 한 줄씩 남겨 지난 날을 다시 본다
T_HOUSE = [('date', 'DATE'), ('house', 'STRING'), ('brand', 'STRING'), ('n_etf', 'INT64'), ('aum_eok', 'FLOAT64'),
           ('focus', 'STRING'), ('top', 'STRING'), ('buys', 'STRING'), ('sells', 'STRING'), ('etfs', 'STRING')]


# AI 해석(pipeline/ai.py) — 운용사 카드 요약은 날짜마다, 새 ETF 분류는 통째로
T_AI_HOUSE = [('date', 'DATE'), ('kind', 'STRING'), ('key', 'STRING'), ('model', 'STRING'), ('text', 'STRING'), ('made_at', 'TIMESTAMP')]
T_AI_CLASS = [('etf_code', 'STRING'), ('strategy', 'STRING'), ('rule', 'STRING'), ('themes', 'STRING'), ('us', 'BOOLEAN'),
              ('why', 'STRING'), ('model', 'STRING'), ('at', 'STRING')]


def load_ai(c, D, house_rows, cls):
    n = {}
    try:
        n['ai_house'] = replace_day(c, 'ai_house', T_AI_HOUSE, house_rows, 'date', D)
        if cls:
            n['ai_class'] = replace_all(c, 'ai_class', T_AI_CLASS, [
                dict(etf_code=k, strategy=v.get('strategy'), rule=v.get('rule'), themes=json.dumps(v.get('themes') or [], ensure_ascii=False),
                     us=v.get('us'), why=v.get('why'), model=v.get('model'), at=v.get('at')) for k, v in cls.items()])
    except Exception as e:
        print('BigQuery AI 적재 실패:', type(e).__name__)
    return n


def iso(d):
    return d if '-' in d else '%s-%s-%s' % (d[:4], d[4:6], d[6:])


def load_house_view(c, D, rows):
    return replace_day(c, 'house_view', T_HOUSE, rows, 'date', D)


def load_all(c, D, master, hold, trades, ret_rows, brief, house_rows=None):
    n = {}
    if house_rows is not None:
        n['house_view'] = load_house_view(c, D, house_rows)
    n['etf_master'] = replace_all(c, 'etf_master', T_MASTER, master)
    n['holdings'] = replace_day(c, 'holdings', T_HOLD, hold, 'date', D)
    n['trades'] = replace_all(c, 'trades', T_TRADE, trades) if trades else 0
    asof = ret_rows[0]['asof'] if ret_rows else D
    n['returns'] = replace_day(c, 'returns', T_RET, ret_rows, 'asof', asof)
    n['daily_brief'] = replace_day(c, 'daily_brief', T_BRIEF,
                                   [dict(date=D, made_at=datetime.datetime.utcnow().isoformat(), pack=json.dumps(brief, ensure_ascii=False))],
                                   'date', D)
    return n


def latest_commentary(c):
    """협의체가 쓴 가장 최근 총평 한 줄(없으면 None)."""
    try:
        rows = list(c.query('SELECT * FROM `%s.%s.commentary` ORDER BY date DESC, made_at DESC LIMIT 1' % (PROJECT, DATASET)).result())
    except Exception as e:
        print('총평 조회 실패:', type(e).__name__)
        return None
    if not rows:
        return None
    r = dict(rows[0])
    out = {}
    for k, v in r.items():
        if isinstance(v, (datetime.date, datetime.datetime)):
            v = v.isoformat()
        out[k] = v
    for k in ('body', 'house_focus', 'points'):
        if isinstance(out.get(k), str):
            try:
                out[k] = json.loads(out[k])
            except ValueError:
                pass
    return out
