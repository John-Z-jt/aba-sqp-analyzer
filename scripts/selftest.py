"""自测：用两种列结构跑通 清洗 → 入库 → 查询。

运行：python scripts/selftest.py
使用本地 SQLite（不配置 Turso），在 data/default/ 下建测试库。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# 强制本地 SQLite：清掉可能存在的 Turso 环境变量
os.environ.pop("TURSO_DATABASE_URL", None)
os.environ.pop("TURSO_AUTH_TOKEN", None)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from sqp.processor import clean_sqp_report, diagnose_columns  # noqa: E402
from sqp.storage import filter_by_keyword, ingest_sqp_upload, list_periods, query_weekly  # noqa: E402


def test_official_chinese():
    """官方中文列（ASIN 视图），含千分位 + 百分号 + 非常规数值。"""
    df = pd.DataFrame({
        "搜索查询": ["portable blender", "smoothie maker", "zero click term"],
        "搜索查询得分": ["3", "15", "28"],
        "搜索查询量": ["1,692", "9,075", "248"],
        "展示次数-总计": ["44,318", "220,386", "248"],
        "展示次数-ASIN数量": ["1,521", "2,553", "0"],
        "展示次数-ASIN份额": ["3.43%", "1.16%", "0%"],
        "点击量-总计": ["697", "3,404", "80"],
        "点击率": ["41.19%", "37.51%", "32.26%"],
        "点击量-ASIN数量": ["38", "32", "11"],
        "点击量-ASIN份额": ["5.45%", "0.94%", "13.75%"],
        "加入购物车-总计": ["41", "120", "2"],
        "加入购物车次数率": ["2.4%", "1.3%", "0.8%"],
        "加入购物车-ASIN数量": ["3", "5", "0"],
        "加入购物车-ASIN份额": ["7.3%", "4.2%", "0%"],
        "购买量-总计": ["45", "108", "1"],
        "购买率": ["2.7%", "1.2%", "0.4%"],
        "购买量-ASIN数量": ["4", "6", "0"],
        "购买量-ASIN份额": ["8.9%", "5.6%", "0%"],
    })
    diag = diagnose_columns(df)
    print("[中文列] 识别：", diag["recognized"])
    print("[中文列] 未识别：", diag["unrecognized"])
    assert diag["has_query"], "搜索词列未识别"
    assert not diag["missing_shares"], "份额列缺失"

    cleaned = clean_sqp_report(df, period_start="2025-11-24", period_end="2025-11-30")
    print("[中文列] 清洗结果：")
    print(cleaned[["search_query", "impression_share", "market_ctr", "own_ctr", "own_cart_rate"]].to_string())
    # 验证：portable blender 全站点击率 = 697/44318 × 100（百分数数值）
    row = cleaned[cleaned["search_query"] == "portable blender"].iloc[0]
    assert abs(row["market_ctr"] - 697 / 44318 * 100) < 1e-9, "全站点击率算错"
    # 验证：自有点击率 = 38/1521 × 100
    assert abs(row["own_ctr"] - 38 / 1521 * 100) < 1e-9, "自有点击率算错"
    # 验证：购买率 = 购买 ÷ 加购（分母是上一环节，不是反过来）
    assert abs(row["market_purchase_rate"] - 45 / 41 * 100) < 1e-9, "全站购买率算错"
    assert abs(row["own_purchase_rate"] - 4 / 3 * 100) < 1e-9, "自有购买率算错"
    assert abs(row["query_score"] - 3) < 1e-9, "查询得分读取错"
    # 验证：展示为 0 的词不产生 inf
    z = cleaned[cleaned["search_query"] == "zero click term"].iloc[0]
    assert pd.isna(z["own_ctr"]), "0 展示应得 None 而非 inf"
    return cleaned


def test_skill_sample():
    """Skill 简化样本：只有四份额，没有 Count 列。"""
    df = pd.read_csv(ROOT / "scripts" / "sample_data" / "sample-sqp-report.csv")
    diag = diagnose_columns(df)
    print("[Skill样本] 识别：", diag["recognized"])
    assert diag["has_query"]
    assert not diag["missing_shares"]
    cleaned = clean_sqp_report(df, period_start="2025-12-01", period_end="2025-12-07")
    print("[Skill样本] 清洗结果：")
    print(cleaned[["search_query", "impression_share", "click_share", "cart_add_share", "purchase_share"]].to_string())
    assert cleaned["market_ctr"].isna().all(), "无 Count 时不应算出市场点击率"
    return cleaned


def test_storage(c1, c2):
    """入库 + 查询 + 去重（同一周重传取最新）。"""
    id1 = ingest_sqp_upload(c1, "week1.xlsx", "2025-11-24", "2025-11-30")
    id2 = ingest_sqp_upload(c2, "week2.csv", "2025-12-01", "2025-12-07")
    print(f"[入库] 批次 {id1}, {id2}")

    periods = list_periods()
    print("[周期列表]", periods)
    assert len(periods) == 2

    df = query_weekly()
    print(f"[查询] {len(df)} 行")
    assert len(df) == len(c1) + len(c2), "查询行数应等于两批之和"

    # 重传周1（模拟修正），行数不变，值应更新
    c1_fix = c1.copy()
    c1_fix.loc[0, "click_share"] = 99.9
    ingest_sqp_upload(c1_fix, "week1_fixed.xlsx", "2025-11-24", "2025-11-30")
    df2 = query_weekly()
    assert len(df2) == len(df), "重传后行数不应增加"
    fixed = df2[(df2["period_start"] == "2025-11-24") &
                (df2["search_query"] == "portable blender")].iloc[0]
    assert abs(fixed["click_share"] - 99.9) < 1e-9, "重传应取最新值"
    print("[去重] 重传后取到最新值 ✓")


def test_real_export():
    """真实美国站导出（冒号分组列名 + 元数据行 + ASIN）。"""
    from sqp.loader import read_sqp_file

    p = Path(r"C:\Users\ebay\Desktop\US_搜索查询绩效_ASIN_视图_简单_Week_2026_11_28.csv")
    if not p.exists():
        print("[真表] 文件不在，跳过")
        return None
    raw, meta = read_sqp_file(p)
    assert meta.get("asin") == "B0D1757PDX", f"ASIN 解析错: {meta}"
    assert meta.get("period_start") == "2026-11-22", f"周起始解析错: {meta}"
    assert meta.get("period_end") == "2026-11-28", f"周结束解析错: {meta}"
    assert len(raw) > 0 and "搜索查询" in raw.columns, "元数据行未正确跳过"

    diag = diagnose_columns(raw)
    assert diag["has_query"]
    assert not diag["missing_shares"], f"真表份额列识别不全: {diag['missing_shares']}"
    # 关键的「加购占比」必须识别为份额而非数量
    raw_to_std = diag["raw_to_std"]
    assert raw_to_std.get("加入购物车：ASIN 加购占比 %") == "cart_add_share", "加购占比被误判"
    assert raw_to_std.get("曝光：曝光总量") == "total_impressions"
    print(f"[真表] 元数据 ✓  核心列识别 {len(diag['recognized'])}/18 ✓")

    cleaned = clean_sqp_report(
        raw, period_start=meta["period_start"], period_end=meta["period_end"]
    )
    row = cleaned[cleaned["search_query"] == "dahua camera"].iloc[0]
    assert abs(row["market_ctr"] - 237 / 15269 * 100) < 1e-9, "真表全站点击率算错"
    assert abs(row["own_ctr"] - 1 / 45 * 100) < 1e-9, "真表自有点击率算错"
    # 真表 dahua camera：全站购买总数 4 / 加购 14 → 28.57%（曾算反为 350%）
    assert abs(row["market_purchase_rate"] - 4 / 14 * 100) < 1e-9, "真表全站购买率算错"
    assert abs(row["impression_share"] - 0.29) < 1e-9, "真表份额读取错"
    assert pd.notna(row["query_score"]), "真表查询得分未入库"
    print("[真表] 数值核对 ✓")
    return cleaned, meta


def test_keyword_filter():
    """精准/包含筛选：多词、大小写、正则特殊字符。"""
    df = pd.DataFrame({
        "search_query": ["dahua camera", "dahua cameras", "DAHUA CAMERA", "ptz camera", "unifi ptz"],
    })
    # 包含：子串命中，大小写不敏感
    r = filter_by_keyword(df, "camera", mode="包含")
    assert set(r["search_query"]) == {"dahua camera", "dahua cameras", "DAHUA CAMERA", "ptz camera"}, "包含匹配错"
    # 精准：完全相等（大小写不敏感），不会带出复数形式
    r = filter_by_keyword(df, "dahua camera", mode="精准")
    assert set(r["search_query"]) == {"dahua camera", "DAHUA CAMERA"}, "精准匹配错"
    # 多词（逗号/空格分隔），命中任一
    r = filter_by_keyword(df, "dahua camera, unifi ptz", mode="精准")
    assert set(r["search_query"]) == {"dahua camera", "DAHUA CAMERA", "unifi ptz"}, "多词精准错"
    r = filter_by_keyword(df, "cameras;ptz", mode="包含")
    assert set(r["search_query"]) == {"dahua cameras", "ptz camera", "unifi ptz"}, "多词包含错"
    # 正则特殊字符当作普通字符（不能当正则解析）
    df2 = pd.DataFrame({"search_query": ["a.b", "axb", "c+d", "cd"]})
    r = filter_by_keyword(df2, "a.b", mode="包含")
    assert list(r["search_query"]) == ["a.b"], "正则字符未转义"
    # 空关键词返回全部
    assert len(filter_by_keyword(df, "  ", mode="精准")) == len(df), "空筛选应返回全部"
    print("[筛选] 精准/包含/多词/大小写/转义 ✓")


if __name__ == "__main__":
    test_keyword_filter()
    c1 = test_official_chinese()
    c2 = test_skill_sample()
    real = test_real_export()
    # 清理测试库，保证可重复运行
    db_path = ROOT / "data" / "default" / "aba_sqp.db"
    if db_path.exists():
        db_path.unlink()
    test_storage(c1, c2)
    if real:
        real_cleaned, real_meta = real
        ingest_sqp_upload(
            real_cleaned, "real_sample.csv",
            real_meta["period_start"], real_meta["period_end"], asin=real_meta["asin"],
        )
        q = query_weekly(asin="B0D1757PDX")
        assert len(q) == len(real_cleaned), "真表入库后查询行数不符"
        assert set(q["asin"].unique()) == {"B0D1757PDX"}, "ASIN 未正确入库"
        print("[真表] 入库+ASIN筛选查询 ✓")
    print("\n全部自测通过 ✓")
