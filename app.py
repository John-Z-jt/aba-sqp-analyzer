"""ABA / SQP 周报分析器。

上传每周 SQP 报表 → 自动解析元数据(ASIN/周) → 二次加工 → 入库 → 按搜索词做周对比。
定位：数据摆清楚，判断留给人。
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from auth.user_context import get_current_user_id, set_current_user_id
from db.database import init_db
from db.turso_config import list_turso_users, turso_configured
from sqp.columns import LABELS_ZH
from sqp.loader import read_sqp_file
from sqp.processor import clean_sqp_report, diagnose_columns
from sqp.storage import (
    delete_upload,
    filter_by_keyword,
    ingest_sqp_upload,
    list_asins,
    list_periods,
    query_weekly,
)

st.set_page_config(page_title="ABA / SQP 周报分析", page_icon="📊", layout="wide")

# 漏斗顺序：四份额一环扣一环；六率按「全站→自有」成对交替（点击/加购/购买各自的对比）
SHARE_COLS = ["impression_share", "click_share", "cart_add_share", "purchase_share"]
DERIVED = [
    "market_ctr", "own_ctr",              # 点击率：全站 → 自有
    "market_cart_rate", "own_cart_rate",  # 加购率：全站 → 自有
    "market_purchase_rate", "own_purchase_rate",  # 购买率：全站 → 自有
]
RATE_COLS = SHARE_COLS + DERIVED
SCORE_LABEL = LABELS_ZH["query_score"]  # 搜索查询得分


def main():
    st.title("ABA / SQP 周报分析器")
    st.caption("上传每周「搜索查询绩效」→ 元数据自动识别 → 二次加工 → 按词做周对比")

    with st.sidebar:
        st.header("设置")
        configured_users = list_turso_users()
        if turso_configured() and configured_users:
            # 云端：下拉选择已配置账号，避免手输拼错
            current = get_current_user_id()
            idx = configured_users.index(current) if current in configured_users else 0
            user = st.selectbox("使用者 ID", options=configured_users, index=idx)
        else:
            # 本地：自由输入
            user = st.text_input("使用者 ID", value=get_current_user_id())
        if user and user != get_current_user_id():
            set_current_user_id(user)
            st.rerun()
        st.caption(
            f"存储：{'Turso 云端' if turso_configured() else '本地 SQLite'} · 用户：{user}"
        )

    tab_upload, tab_compare, tab_manage = st.tabs(["上传报表", "周对比", "数据管理"])

    # ---------------- 上传 ----------------
    with tab_upload:
        st.subheader("上传 SQP 报表")
        st.markdown(
            "支持 Excel / CSV。自动跳过元数据行、识别 ASIN 与报告周，并自动计算漏斗转化率。"
        )
        uploaded = st.file_uploader("选择报表文件", type=["xlsx", "xls", "csv"])

        if uploaded is not None:
            try:
                raw, meta = read_sqp_file(uploaded)
            except Exception as e:
                st.error(f"读取文件失败：{e}")
                st.stop()

            st.success(f"读取成功：{len(raw)} 行 × {len(raw.columns)} 列")

            with st.expander("元数据识别结果", expanded=True):
                c1, c2, c3 = st.columns(3)
                with c1:
                    st.write("**ASIN**")
                    st.code(meta.get("asin") or "未识别")
                with c2:
                    st.write("**周起始**")
                    st.code(meta.get("period_start") or "未识别")
                with c3:
                    st.write("**周结束**")
                    st.code(meta.get("period_end") or "未识别")

            today = date.today()
            last_monday = today - timedelta(days=today.weekday() + 7)
            try:
                default_start = date.fromisoformat(meta["period_start"]) if meta.get("period_start") else last_monday
                default_end = date.fromisoformat(meta["period_end"]) if meta.get("period_end") else default_start + timedelta(days=6)
            except ValueError:
                default_start, default_end = last_monday, last_monday + timedelta(days=6)
            c1, c2 = st.columns(2)
            with c1:
                p_start = st.date_input("周期起始", value=default_start)
            with c2:
                p_end = st.date_input("周期结束", value=default_end)

            diag = diagnose_columns(raw)
            with st.expander("列名识别结果（点击展开）", expanded=not diag["has_query"]):
                st.write("**已识别：**")
                st.json(diag["recognized"])
                if diag["missing_shares"]:
                    st.warning(f"缺少份额列：{[LABELS_ZH.get(x, x) for x in diag['missing_shares']]}")
                if diag["unrecognized"]:
                    st.write("**未识别的列**（价格/配送速度等非漏斗指标可忽略）：")
                    st.write(diag["unrecognized"])

            override_map: dict[str, str] = {}
            if not diag["has_query"]:
                st.error("未识别到搜索词列，必须手动指定才能继续。")
                chosen = st.selectbox("哪一列是搜索词？", options=list(raw.columns))
                override_map[chosen] = "search_query"

            if st.button("确认入库", type="primary"):
                try:
                    cleaned = clean_sqp_report(
                        raw,
                        period_start=p_start.isoformat(),
                        period_end=p_end.isoformat(),
                        column_map=override_map or None,
                    )
                    upload_id = ingest_sqp_upload(
                        cleaned,
                        uploaded.name,
                        p_start.isoformat(),
                        p_end.isoformat(),
                        asin=meta.get("asin", ""),
                    )
                    st.success(f"入库完成：{len(cleaned)} 行，批次 #{upload_id}")
                    show_cols = ["search_query", "query_score"] + SHARE_COLS + [
                        "market_ctr", "own_ctr", "market_cart_rate", "own_cart_rate",
                        "market_purchase_rate", "own_purchase_rate",
                    ]
                    st.dataframe(cleaned[show_cols].head(10), width="stretch")
                except Exception as e:
                    st.error(f"入库失败：{e}")

    # ---------------- 周对比 ----------------
    with tab_compare:
        init_db()
        asins = list_asins()
        if not asins:
            st.info("还没有数据，请先在「上传报表」页上传至少一个周期的 SQP 报表。")
            st.stop()

        st.subheader("周对比")
        asin = st.selectbox("选择 ASIN", options=asins)
        periods = list_periods()
        periods = [p for p in periods if not p.get("asins") or asin in p["asins"].split(",")]
        options = {f"{p['period_start']} ~ {p['period_end']}": p["period_start"] for p in periods}
        if not options:
            st.info("该 ASIN 还没有数据")
            st.stop()
        selected_labels = st.multiselect(
            "选择要对比的周期（可多选）",
            options=list(options.keys()),
            default=list(options.keys())[:min(4, len(options))],
        )
        selected_periods = [options[label] for label in selected_labels]
        if not selected_periods:
            st.warning("请至少选择一个周期")
            st.stop()

        kw_col, mode_col = st.columns([3, 1])
        with kw_col:
            keyword = st.text_input(
                "筛选搜索词（留空看全部）",
                value="",
                help="多个词用逗号/分号分隔，命中任意一个即可（搜索词含空格，不要用空格分隔）",
            )
        with mode_col:
            match_mode = st.radio(
                "匹配模式", ["包含", "精准"], horizontal=True,
                help="包含=子串匹配；精准=完全相等（大小写不敏感）",
            )
        df = query_weekly(selected_periods, asin=asin)
        if df.empty:
            st.info("所选周期没有数据")
            st.stop()
        df = filter_by_keyword(df, keyword, mode=match_mode)

        st.caption(f"共 {len(df)} 个搜索词 · {len(selected_periods)} 个周期")

        # 每个周期内的列顺序：得分 → 四份额 → 六率（全站/自有成对）
        period_order = sorted(selected_periods)
        metric_order = [m for m in ["query_score"] + RATE_COLS if m in df.columns]
        pivot = df.pivot_table(
            index="search_query",
            columns="period_start",
            values=metric_order,
            aggfunc="first",
        )
        # pivot_table 会按字母重排 columns，这里强制回到指定顺序
        ordered_cols = [
            (m, p) for m in metric_order for p in period_order
            if (m, p) in pivot.columns
        ]
        pivot = pivot[ordered_cols]
        pivot.columns = [f"{LABELS_ZH.get(c[0], c[0])} @{c[1]}" for c in pivot.columns]
        pivot = pivot.reset_index()

        # 按最新周期的「搜索查询得分」升序：得分越小 = 排名越靠前 = 词影响越大
        latest = max(selected_periods)
        score_col = f"{SCORE_LABEL} @{latest}"
        if score_col in pivot.columns:
            pivot = pivot.sort_values(score_col, ascending=True, na_position="last").reset_index(drop=True)

        latest_df = df[df["period_start"] == latest].set_index("search_query")
        if not latest_df.empty:
            gaps = []
            for q in pivot["search_query"]:
                if q not in latest_df.index:
                    gaps.append("—")
                    continue
                r = latest_df.loc[q]
                labels = []
                pairs = [
                    ("点击份额", "click_share", "impression_share"),
                    ("加购份额", "cart_add_share", "click_share"),
                    ("购买份额", "purchase_share", "cart_add_share"),
                ]
                for name, upper, lower in pairs:
                    u, l = r.get(upper), r.get(lower)
                    if pd.notna(u) and pd.notna(l) and l and l > 0 and u / l < 0.7:
                        labels.append(f"{name}断崖")
                gaps.append(" / ".join(labels) if labels else "")
            # 搜索词 → 得分(各周) → 诊断 → 四份额 → 六率
            score_count = len([c for c in pivot.columns if c.startswith(f"{SCORE_LABEL} @")])
            pivot.insert(1 + score_count, f"诊断 @{latest}", gaps)

        st.dataframe(
            pivot,
            width="stretch",
            height=600,
            column_config={
                c: st.column_config.NumberColumn(
                    c, format="%d" if c.startswith(f"{SCORE_LABEL} @") else "%.2f"
                )
                for c in pivot.columns
                if c != "search_query" and not c.startswith("诊断")
            },
        )

        if len(selected_periods) >= 2:
            st.subheader("环比变化（最新周 vs 上一周）")
            prev, cur = sorted(selected_periods)[-2:]
            prev_df = df[df["period_start"] == prev].set_index("search_query")
            cur_df = df[df["period_start"] == cur].set_index("search_query")
            common = cur_df.index.intersection(prev_df.index)
            if len(common) == 0:
                st.info("两周没有共同的搜索词")
            else:
                focus = st.multiselect(
                    "选择要看环比变化的指标",
                    options=SHARE_COLS + ["own_ctr", "own_cart_rate", "own_purchase_rate"],
                    default=["impression_share", "click_share", "purchase_share", "own_ctr"],
                    format_func=lambda x: LABELS_ZH.get(x, x),
                )
                delta_rows = []
                for q in common:
                    row = {"search_query": q}
                    for metric in focus:
                        a, b = prev_df.loc[q].get(metric), cur_df.loc[q].get(metric)
                        if pd.notna(a) and pd.notna(b) and a and a > 0:
                            row[f"{LABELS_ZH.get(metric, metric)} 环比%"] = (b - a) / a * 100
                        else:
                            row[f"{LABELS_ZH.get(metric, metric)} 环比%"] = None
                    delta_rows.append(row)
                delta_df = pd.DataFrame(delta_rows).set_index("search_query")
                st.dataframe(
                    delta_df.style.format("{:.1f}%", na_rep="—").apply(
                        lambda col: [
                            "color: #c0392b" if isinstance(v, (int, float)) and v > 0
                            else "color: #27ae60" if isinstance(v, (int, float)) and v < 0
                            else ""
                            for v in col
                        ]
                    ),
                    width="stretch",
                    height=500,
                )
                st.caption("红=上升，绿=下降（A股习惯配色：涨红跌绿）")

    # ---------------- 数据管理 ----------------
    with tab_manage:
        init_db()
        st.subheader("已入库批次")
        periods = list_periods()
        if not periods:
            st.info("暂无数据")
        else:
            mgr = pd.DataFrame(periods)[
                ["upload_id", "period_start", "period_end", "asins", "rows", "last_upload", "source_filename"]
            ]
            mgr.columns = ["批次ID", "周期起始", "周期结束", "ASIN", "行数", "上传时间", "源文件"]
            st.dataframe(mgr, width="stretch")
            st.subheader("删除批次")
            to_delete = st.selectbox(
                "选择要删除的批次",
                options=[None] + [int(p["upload_id"]) for p in periods],
                format_func=lambda x: "选择..." if x is None else f"#{x}",
            )
            if to_delete and st.button("确认删除", type="secondary"):
                delete_upload(int(to_delete))
                st.success(f"已删除批次 #{to_delete}")
                st.rerun()


if __name__ == "__main__":
    main()
