"""SQP 报表读取：自动识别并跳过元数据行，解析 ASIN / 报告周 / 报告日期。

真实导出（美国站）第一行形如：
ASIN 或商品=["B0D1757PDX"],报告范围=["每周"],选择周=["周 48 | 2026-11-22 - 2026-11-28 2026"]
第二行才是表头。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

_KEY_HEADER = "搜索查询"


def read_sqp_file(file_obj_or_path: Any) -> tuple[pd.DataFrame, dict[str, str]]:
    """读取报表，返回 (数据表, 元数据)。元数据含 asin / period_start / period_end / report_date。"""
    meta: dict[str, str] = {}

    # 先按字节流读第一行（支持上传的 UploadedFile 和本地路径）
    if hasattr(file_obj_or_path, "seek"):
        file_obj_or_path.seek(0)
        first_line = file_obj_or_path.readline()
        if isinstance(first_line, bytes):
            first_line = first_line.decode("utf-8-sig", errors="replace")
        file_obj_or_path.seek(0)
        raw_text = first_line
    else:
        with open(file_obj_or_path, "r", encoding="utf-8-sig", errors="replace") as f:
            raw_text = f.readline()

    # 判断第一行是否元数据：不含"搜索查询"且含 ASIN/报告范围 等标记
    has_meta = (_KEY_HEADER not in raw_text) and (
        "ASIN" in raw_text or "报告范围" in raw_text or "选择周" in raw_text
    )
    skiprows = 1 if has_meta else 0

    if has_meta:
        meta.update(_parse_meta(raw_text))

    # 读表
    if hasattr(file_obj_or_path, "seek"):
        file_obj_or_path.seek(0)
    name = getattr(file_obj_or_path, "name", "")
    if str(name).lower().endswith(".csv") or str(file_obj_or_path).lower().endswith(".csv"):
        try:
            df = pd.read_csv(file_obj_or_path, encoding="utf-8-sig", skiprows=skiprows)
        except UnicodeDecodeError:
            if hasattr(file_obj_or_path, "seek"):
                file_obj_or_path.seek(0)
            df = pd.read_csv(file_obj_or_path, encoding="gbk", skiprows=skiprows)
    else:
        df = pd.read_excel(file_obj_or_path, skiprows=skiprows)

    # 元数据没给周期时，从行内「报告日期」列兜底
    if not meta.get("period_start") and "报告日期" in df.columns:
        dates = pd.to_datetime(df["报告日期"], errors="coerce").dropna()
        if not dates.empty:
            d = dates.iloc[0].date().isoformat()
            meta["period_start"] = d
            meta["period_end"] = d
            meta["report_date"] = d

    return df, meta


def _parse_meta(line: str) -> dict[str, str]:
    """从元数据行里抠出 ASIN、周起止、报告日期。"""
    meta: dict[str, str] = {}

    # 亚马逊导出有两种写法：ASIN=["xxx"] 和 ASIN或商品=["xxx"]，都要兼容
    m = re.search(r'ASIN(?:\s*或商品)?\s*=\s*\["([^"]+)"\]', line)
    if m:
        meta["asin"] = m.group(1).strip()

    # 选择周=["周 48 | 2026-11-22 - 2026-11-28 2026"]
    m = re.search(r"选择周\s*=\s*\[\"[^\"]*?(\d{4}-\d{2}-\d{2})\s*-\s*(\d{4}-\d{2}-\d{2})", line)
    if m:
        meta["period_start"] = m.group(1)
        meta["period_end"] = m.group(2)
    else:
        # 退化：抓任意两个日期
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", line)
        if len(dates) >= 2:
            meta["period_start"], meta["period_end"] = dates[0], dates[1]
        elif len(dates) == 1:
            meta["period_start"] = meta["period_end"] = dates[0]

    return meta
