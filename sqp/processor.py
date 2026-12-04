"""SQP 报表清洗与二次加工。

三条原则（来自对官方口径的核对）：
1. 官方四份额直接用，不重算
2. 官方 Rate 列（分母=搜索查询量）只作参照，不用于漏斗判断
3. 漏斗转化率自己用 Count 重算：分母=上一环节
   - 全站点击率 = 全站点击 ÷ 全站展示
   - 全站加购率 = 全站加购 ÷ 全站点击
   - 全站加购转购买 = 全站购买 ÷ 全站加购
   - 自有（品牌/ASIN）同款三率
"""
from __future__ import annotations

import math
import re
from typing import Any

import pandas as pd

from sqp.columns import STD, build_column_map


def _to_number(value: Any) -> float | None:
    """把单元格转成数值：兼容 1,234 / 12.5% / '1.2万' / 空值。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    s = str(value).strip()
    if not s or s in {"-", "--", "N/A", "n/a", "nan", "NaN"}:
        return None
    multiplier = 1.0
    if s.endswith("%"):
        s = s[:-1].strip()
        multiplier = 1.0  # 百分比数值本体保留（如 41.19% -> 41.19，份额单位）
    if s.endswith("万"):
        s = s[:-1].strip()
        multiplier = 10000.0
    elif s.endswith("w") or s.endswith("W"):
        s = s[:-1].strip()
        multiplier = 10000.0
    s = s.replace(",", "").replace(" ", "")
    try:
        f = float(s) * multiplier
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def _safe_div(a: float | None, b: float | None) -> float | None:
    """分母为空或 0 时返回 None，避免 inf。"""
    if a is None or b is None or b == 0:
        return None
    result = a / b
    return result if math.isfinite(result) else None


def diagnose_columns(df: pd.DataFrame) -> dict[str, Any]:
    """上传后先跑这个，返回识别情况供 UI 展示 / 用户核对。"""
    raw_to_std, std_to_raw = build_column_map(list(df.columns))
    missing_shares = [s for s in ["impression_share", "click_share", "cart_add_share", "purchase_share"]
                      if s not in std_to_raw]
    return {
        "raw_to_std": raw_to_std,
        "std_to_raw": std_to_raw,
        "recognized": std_to_raw,
        "missing_shares": missing_shares,
        "has_query": "search_query" in std_to_raw,
        "has_counts": any(k in std_to_raw for k in ["total_clicks", "total_impressions"]),
        "unrecognized": [str(c) for c in df.columns if str(c) not in raw_to_std],
        "rows": len(df),
    }


def clean_sqp_report(
    df: pd.DataFrame,
    *,
    period_start: str,
    period_end: str,
    column_map: dict[str, str] | None = None,
) -> pd.DataFrame:
    """清洗成标准 DataFrame（标准列名 + period_start/period_end）。

    column_map：外部可传 {原始列名: 标准名} 覆盖自动识别，用于校准真表。
    """
    if column_map is None:
        raw_to_std, std_to_raw = build_column_map(list(df.columns))
    else:
        raw_to_std = column_map
        std_to_raw = {v: k for k, v in column_map.items()}

    if "search_query" not in std_to_raw:
        raise ValueError(
            "未识别到搜索词列（需要类似'搜索查询'/'Search Query'的列）。"
            "请在列名校准区手动指定。"
        )

    out = pd.DataFrame()
    out["search_query"] = df[std_to_raw["search_query"]].astype(str).str.strip()
    out = out[out["search_query"].notna() & (out["search_query"] != "") & (out["search_query"].str.lower() != "nan")]
    out = out.reset_index(drop=True)

    # 数值列：直接给（份额 + 官方 Count + 官方 Rate）
    for canonical in STD:
        if canonical == "search_query" or canonical not in std_to_raw:
            continue
        out[canonical] = df[std_to_raw[canonical]].map(_to_number).reset_index(drop=True)

    # 二次加工：漏斗转化率（分母=上一环节），只在有对应 Count 列时算。
    # 统一 ×100 转成百分数数值（与官方份额口径一致：0.29 表示 0.29%）。
    def _col(name: str) -> list[float | None]:
        return list(out[name]) if name in out.columns else [None] * len(out)

    def _pct(a: float | None, b: float | None) -> float | None:
        v = _safe_div(a, b)
        return v * 100 if v is not None else None

    out["market_ctr"] = [_pct(c, i) for c, i in zip(_col("total_clicks"), _col("total_impressions"))]
    out["market_cart_rate"] = [_pct(a, c) for a, c in zip(_col("total_cart_adds"), _col("total_clicks"))]
    out["market_purchase_rate"] = [_pct(p, a) for p, a in zip(_col("total_purchases"), _col("total_cart_adds"))]
    out["own_ctr"] = [_pct(c, i) for c, i in zip(_col("own_clicks"), _col("own_impressions"))]
    out["own_cart_rate"] = [_pct(a, c) for a, c in zip(_col("own_cart_adds"), _col("own_clicks"))]
    out["own_purchase_rate"] = [_pct(p, a) for p, a in zip(_col("own_purchases"), _col("own_cart_adds"))]

    out["period_start"] = period_start
    out["period_end"] = period_end
    return out
