"""SQP 入库与周对比查询。

去重规则：同一 (ASIN, 搜索词, 周期起始) 只保留最新上传批次的行——重传修正时自动覆盖旧数据。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from db.database import UPLOAD_INSERT_SQL, _null_float, get_connection, init_db

REPORT_TYPE = "sqp"

_STORAGE_COLS = [
    "asin", "search_query", "query_score", "period_start", "period_end",
    "query_volume",
    "impression_share", "click_share", "cart_add_share", "purchase_share",
    "total_impressions", "total_clicks", "total_cart_adds", "total_purchases",
    "own_impressions", "own_clicks", "own_cart_adds", "own_purchases",
    "official_ctr", "official_cart_rate", "official_purchase_rate",
    "market_ctr", "market_cart_rate", "market_purchase_rate",
    "own_ctr", "own_cart_rate", "own_purchase_rate",
]

_INSERT_SQP_SQL = f"""
INSERT INTO sqp_weekly (
    upload_id, {', '.join(_STORAGE_COLS)}
) VALUES ({', '.join(['?'] * (len(_STORAGE_COLS) + 1))})
"""


def ingest_sqp_upload(
    df: pd.DataFrame,
    source_filename: str,
    period_start: str,
    period_end: str,
    asin: str = "",
) -> int:
    """上传即写库：写 uploads 批次 + sqp_weekly 明细。"""
    init_db()
    if df.empty:
        raise ValueError("SQP 报表无有效数据，未入库")

    uploaded_at = datetime.now().isoformat(timespec="seconds")
    asin = str(asin or "").strip()

    def build_rows(upload_id: int) -> list[tuple]:
        rows = []
        for record in df.to_dict("records"):
            values = [upload_id]
            for col in _STORAGE_COLS:
                val = record.get(col)
                if col == "asin":
                    values.append(asin)
                elif col == "search_query":
                    values.append(str(val) if val is not None else "")
                elif col in ("period_start", "period_end"):
                    values.append(str(val) if val is not None else "")
                else:
                    values.append(_null_float(val))
            rows.append(tuple(values))
        return rows

    with get_connection() as conn:
        cur = conn.execute(
            UPLOAD_INSERT_SQL,
            (REPORT_TYPE, uploaded_at, period_start, period_end, source_filename),
        )
        if cur.lastrowid is None:
            raise RuntimeError("入库失败：未获得 upload_id")
        upload_id = int(cur.lastrowid)
        rows = build_rows(upload_id)
        if rows:
            try:
                conn.executemany(_INSERT_SQP_SQL, rows)
            except Exception:
                conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
                raise
    return upload_id


def list_periods() -> list[dict[str, Any]]:
    """列出已入库的周期（供 UI 选择对比哪几周）。"""
    init_db()
    with get_connection() as conn:
        try:
            rows = conn.execute(
                """
                SELECT u.upload_id, u.period_start, u.period_end, u.uploaded_at,
                       u.source_filename,
                       (SELECT COUNT(*) FROM sqp_weekly s WHERE s.upload_id = u.upload_id) AS n,
                       (SELECT GROUP_CONCAT(DISTINCT s.asin) FROM sqp_weekly s
                        WHERE s.upload_id = u.upload_id) AS asins
                FROM uploads u
                WHERE u.report_type = ?
                ORDER BY u.period_start DESC, u.uploaded_at DESC
                """,
                (REPORT_TYPE,),
            ).fetchall()
        except Exception:
            rows = conn.execute(
                """
                SELECT u.upload_id, u.period_start, u.period_end, u.uploaded_at,
                       u.source_filename,
                       (SELECT COUNT(*) FROM sqp_weekly s WHERE s.upload_id = u.upload_id) AS n
                FROM uploads u
                WHERE u.report_type = ?
                ORDER BY u.period_start DESC, u.uploaded_at DESC
                """,
                (REPORT_TYPE,),
            ).fetchall()
    out = []
    for r in rows:
        item = {
            "upload_id": int(r["upload_id"]),
            "period_start": str(r["period_start"]),
            "period_end": str(r["period_end"]),
            "rows": int(r["n"]),
            "last_upload": str(r["uploaded_at"]),
            "source_filename": str(r["source_filename"]),
            "asins": str(r["asins"]) if "asins" in r.keys() else "",
        }
        out.append(item)
    return out


def list_asins() -> list[str]:
    init_db()
    with get_connection() as conn:
        try:
            rows = conn.execute(
                "SELECT DISTINCT asin FROM sqp_weekly WHERE asin != '' ORDER BY asin"
            ).fetchall()
            return [str(r["asin"]) for r in rows]
        except Exception:
            return []


def query_weekly(
    periods: list[str] | None = None,
    asin: str | None = None,
) -> pd.DataFrame:
    """取每个 (ASIN, 搜索词, 周期) 最新一行。"""
    init_db()
    params: list[Any] = [REPORT_TYPE]
    sql_where = "WHERE u.report_type = ?"
    if periods:
        placeholders = ",".join(["?"] * len(periods))
        sql_where += f" AND s.period_start IN ({placeholders})"
        params.extend(periods)
    if asin:
        sql_where += " AND s.asin = ?"
        params.append(asin)

    sql = f"""
    WITH ranked AS (
        SELECT s.*,
               ROW_NUMBER() OVER (
                   PARTITION BY s.asin, s.search_query, s.period_start
                   ORDER BY u.uploaded_at DESC, s.upload_id DESC
               ) AS rn
        FROM sqp_weekly s
        JOIN uploads u ON u.upload_id = s.upload_id
        {sql_where}
    )
    SELECT * FROM ranked WHERE rn = 1
    ORDER BY period_start, search_query
    """
    with get_connection() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()

    if not rows:
        return pd.DataFrame()

    data = []
    for r in rows:
        rec = dict(r)
        rec.pop("rn", None)
        rec.pop("id", None)
        data.append(rec)
    return pd.DataFrame(data)


def delete_upload(upload_id: int) -> int:
    """删除单个上传批次。"""
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM sqp_weekly WHERE upload_id = ?", (upload_id,))
        conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
    return 1


def filter_by_keyword(
    df: pd.DataFrame, keyword: str, mode: str = "包含"
) -> pd.DataFrame:
    """按搜索词筛选。mode='精准' 完全相等（大小写不敏感），'包含' 子串匹配。

    keyword 支持多个词，用逗号/中文逗号/分号/换行分隔（不能用空格——搜索词本身带空格），
    命中任意一个即保留。精准模式用于词多时锁定个别词，避免包含匹配带出一堆相似词。
    """
    if not keyword or not keyword.strip():
        return df
    import re

    terms = [
        t.strip().lower()
        for t in re.split(r"[,，;；\n\r]+", keyword.strip())
        if t.strip()
    ]
    if not terms:
        return df
    col = df["search_query"].fillna("").astype(str)
    if mode == "精准":
        mask = col.str.strip().str.lower().isin(terms)
    else:
        pattern = "|".join(re.escape(t) for t in terms)
        mask = col.str.contains(pattern, case=False, na=False, regex=True)
    return df[mask]


def delete_period(period_start: str, period_end: str | None = None) -> int:
    """删除某周期的全部数据（含批次），返回删除的批次数。"""
    init_db()
    with get_connection() as conn:
        if period_end is None:
            ids = [int(r["upload_id"]) for r in conn.execute(
                "SELECT upload_id FROM uploads WHERE report_type=? AND period_start=?",
                (REPORT_TYPE, period_start),
            ).fetchall()]
        else:
            ids = [int(r["upload_id"]) for r in conn.execute(
                "SELECT upload_id FROM uploads WHERE report_type=? AND period_start=? AND period_end=?",
                (REPORT_TYPE, period_start, period_end),
            ).fetchall()]
        for uid in ids:
            delete_upload(uid)
        return len(ids)
