"""数据库层：本地 SQLite 与 Turso HTTP 双后端。

表结构按 ABA/SQP 周粒度报表设计：
- uploads：上传批次
- sqp_weekly：每个搜索词在一周内的份额、Count 与二次加工漏斗转化率

要点：
- 官方 Rate 列（除以搜索量）单独存 official_*，不参与漏斗判断
- 漏斗转化率自己用 Count 重算（分母=上一环节）：market_* / own_*
- 写库前 inf/NaN 统一转 NULL（SQP 里展示为 0 会产生 inf）
"""
from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable

from auth.user_context import get_current_user_id, get_user_data_dir
from db.turso_config import get_turso_credentials, turso_configured
from db.turso_http import HttpExecuteResult, TursoHttpClient

INIT_DB_SCRIPT = """
CREATE TABLE IF NOT EXISTS uploads (
    upload_id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    source_filename TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sqp_weekly (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    upload_id INTEGER NOT NULL,
    asin TEXT NOT NULL DEFAULT '',
    search_query TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    query_score REAL,
    query_volume REAL,
    -- 官方四份额（直接给，不重算）
    impression_share REAL,
    click_share REAL,
    cart_add_share REAL,
    purchase_share REAL,
    -- 官方 Count：总计（全站）
    total_impressions REAL,
    total_clicks REAL,
    total_cart_adds REAL,
    total_purchases REAL,
    -- 官方 Count：自有（品牌 / ASIN 视图）
    own_impressions REAL,
    own_clicks REAL,
    own_cart_adds REAL,
    own_purchases REAL,
    -- 官方 Rate 列（分母=搜索查询量），仅作参照，不用于漏斗
    official_ctr REAL,
    official_cart_rate REAL,
    official_purchase_rate REAL,
    -- 二次加工：漏斗转化率（分母=上一环节）
    market_ctr REAL,
    market_cart_rate REAL,
    market_purchase_rate REAL,
    own_ctr REAL,
    own_cart_rate REAL,
    own_purchase_rate REAL,
    FOREIGN KEY (upload_id) REFERENCES uploads(upload_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sqp_weekly_query_period
    ON sqp_weekly(asin, search_query, period_start, upload_id);
CREATE INDEX IF NOT EXISTS idx_uploads_type_time
    ON uploads(report_type, uploaded_at);
"""

UPLOAD_INSERT_SQL = """
INSERT INTO uploads (report_type, uploaded_at, period_start, period_end, source_filename)
VALUES (?, ?, ?, ?, ?)
"""

_INIT_FLAGS: set[str] = set()


def _null_float(val) -> float | None:
    """写库前把 inf / NaN 转 NULL，避免 Turso 400。"""
    if val is None:
        return None
    try:
        if isinstance(val, float) and not math.isfinite(val):
            return None
        fvalue = float(val)
    except (TypeError, ValueError):
        return None
    return fvalue if math.isfinite(fvalue) else None


def get_db_path() -> Path:
    return get_user_data_dir() / "aba_sqp.db"


def _split_sql_script(sql_script: str) -> list[str]:
    return [part.strip() for part in sql_script.split(";") if part.strip()]


class _DictRow(dict):
    pass


class _TursoCursor:
    def __init__(self, result: HttpExecuteResult | None):
        self._result = result
        self.lastrowid = result.last_insert_rowid if result else None
        self.rowcount = result.rowcount if result else 0

    def fetchall(self) -> list[_DictRow]:
        if self._result is None:
            return []
        columns = self._result.columns
        rows: list[_DictRow] = []
        for row in self._result.rows:
            if columns:
                rows.append(_DictRow(dict(zip(columns, row))))
            else:
                rows.append(_DictRow({"value": row[0] if row else None}))
        return rows


class _TursoConnection:
    def __init__(self, url: str, token: str):
        self._client = TursoHttpClient(url, token)
        self.row_factory = sqlite3.Row

    def execute(self, sql: str, parameters: Iterable[Any] | None = None) -> _TursoCursor:
        return _TursoCursor(self._client.execute(sql, parameters))

    def executemany(self, sql: str, seq_of_parameters: Iterable[Iterable[Any]]) -> _TursoCursor:
        return _TursoCursor(self._client.execute_many(sql, seq_of_parameters))

    def executescript(self, sql_script: str) -> None:
        statements = _split_sql_script(sql_script)
        if not statements:
            return
        if len(statements) == 1:
            self.execute(statements[0])
            return
        self._client.execute_batch(statements)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None

    def close(self) -> None:
        self._client.close()


def _session_cache_key(user_id: str, url: str) -> str:
    return f"_aba_turso_conn_{user_id}_{hash(url)}"


def _get_cached_conn(user_id: str, url: str) -> _TursoConnection | None:
    try:
        import streamlit as st

        conn = st.session_state.get(_session_cache_key(user_id, url))
        if isinstance(conn, _TursoConnection) and not conn._client.closed:
            return conn
    except Exception:
        pass
    return None


def _set_cached_conn(user_id: str, url: str, conn: _TursoConnection) -> None:
    try:
        import streamlit as st

        st.session_state[_session_cache_key(user_id, url)] = conn
    except Exception:
        pass


def _init_flag_key() -> str:
    if turso_configured():
        return f"aba_db_initialized_{get_current_user_id()}"
    return f"aba_db_initialized_local_{get_user_data_dir()}"


def _migrate_columns(conn) -> None:
    """老库兼容：sqp_weekly 缺列时补上（asin / query_score）。"""
    try:
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(sqp_weekly)").fetchall()}
    except Exception:
        return
    if not cols:
        return
    if "asin" not in cols:
        conn.execute("ALTER TABLE sqp_weekly ADD COLUMN asin TEXT NOT NULL DEFAULT ''")
    if "query_score" not in cols:
        conn.execute("ALTER TABLE sqp_weekly ADD COLUMN query_score REAL")


def init_db() -> None:
    key = _init_flag_key()
    initialized = False
    try:
        import streamlit as st

        initialized = bool(st.session_state.get(key))
    except Exception:
        pass
    if initialized or key in _INIT_FLAGS:
        return
    with get_connection() as conn:
        conn.executescript(INIT_DB_SCRIPT)
        _migrate_columns(conn)
    try:
        import streamlit as st

        st.session_state[key] = True
    except Exception:
        pass
    _INIT_FLAGS.add(key)


@contextmanager
def get_connection():
    if turso_configured():
        creds = get_turso_credentials()
        if creds is None:
            raise RuntimeError(
                f"未配置用户 {get_current_user_id()} 的 Turso 连接（turso.databases / turso.tokens）"
            )
        url, token = creds
        user_id = get_current_user_id()
        conn = _get_cached_conn(user_id, url)
        if conn is None:
            conn = _TursoConnection(url, token)
            _set_cached_conn(user_id, url, conn)
        close_after = False
    else:
        conn = sqlite3.connect(get_db_path(), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        close_after = True
    try:
        yield conn
        conn.commit()
    finally:
        if close_after:
            conn.close()
