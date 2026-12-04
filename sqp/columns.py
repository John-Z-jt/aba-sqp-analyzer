"""SQP 列名映射：把各家导出的列名统一成内部标准名。

覆盖范围：
- 官方中文（搜索查询 / 展示次数-总计 / 展示次数-ASIN份额 / 点击率 ...）
- 官方英文（Search Query / Impressions - Total / Brand Click Share ...）
- Skill 简化样本（Search Query + 四个 Brand * Share）
- 品牌视图与 ASIN 视图：own_* 同时兼容"品牌数量"和"ASIN 数量"

匹配分两层：
1. 精确别名表（列名归一化后查表）——稳
2. 关键词兜底（按顺序，具体在前）——宽松
"""
from __future__ import annotations

import re
from typing import Any

# 内部标准列名
STD = [
    "search_query",
    "query_score",
    "query_volume",
    "impression_share",
    "click_share",
    "cart_add_share",
    "purchase_share",
    "total_impressions",
    "total_clicks",
    "total_cart_adds",
    "total_purchases",
    "own_impressions",
    "own_clicks",
    "own_cart_adds",
    "own_purchases",
    "official_ctr",
    "official_cart_rate",
    "official_purchase_rate",
]

LABELS_ZH = {
    "search_query": "搜索词",
    "query_score": "搜索查询得分",
    "query_volume": "搜索量",
    "impression_share": "展示份额",
    "click_share": "点击份额",
    "cart_add_share": "加购份额",
    "purchase_share": "购买份额",
    "total_impressions": "全站展示",
    "total_clicks": "全站点击",
    "total_cart_adds": "全站加购",
    "total_purchases": "全站购买",
    "own_impressions": "自有展示",
    "own_clicks": "自有点击",
    "own_cart_adds": "自有加购",
    "own_purchases": "自有购买",
    "official_ctr": "官方点击率(÷搜索量)",
    "official_cart_rate": "官方加购率(÷搜索量)",
    "official_purchase_rate": "官方购买率(÷搜索量)",
    "market_ctr": "全站点击率(÷展示)",
    "market_cart_rate": "全站加购率(÷点击)",
    "market_purchase_rate": "全站加购转购买(÷加购)",
    "own_ctr": "自有点击率(÷展示)",
    "own_cart_rate": "自有加购率(÷点击)",
    "own_purchase_rate": "自有加购转购买(÷加购)",
}


def normalize_header(name: Any) -> str:
    """列名归一化：去 BOM、去括号内容、小写、去所有分隔符。"""
    s = str(name).replace("\ufeff", "").strip()
    s = re.sub(r"[（(][^）)]*[）)]", "", s)  # 去括号说明，如 点击率(CTR)
    s = s.lower()
    s = re.sub(r"[\s_\-—·:：/\\]+", "", s)
    return s


# 精确别名：normalize_header 后的键
_ALIASES: dict[str, str] = {}

def _register(canonical: str, aliases: list[str]) -> None:
    for alias in aliases:
        _ALIASES[normalize_header(alias)] = canonical


_register("search_query", [
    "搜索查询", "用户搜索词", "搜索词", "查询词", "search query", "searchquery",
    "customer search term", "search term",
])
_register("query_score", [
    "搜索查询得分", "查询得分", "search query score", "query score", "searchqueryscore",
])
_register("query_volume", [
    "搜索查询量", "查询量", "搜索量", "search query volume", "query volume", "searchvolume",
])

_register("impression_share", [
    "展示次数-asin份额", "展示次数-品牌份额", "展示次数-asin占有率", "展示次数-品牌占有率",
    "品牌展示份额", "asin展示份额", "展示份额", "品牌占有率", "展示占有率",
    "brand impression share", "asin impression share", "impression share",
    "brandimpression share", "brandimpressionshare", "asinimpressionshare", "impressionshare",
])
_register("click_share", [
    "点击量-asin份额", "点击量-品牌份额", "品牌点击份额", "asin点击份额", "点击份额",
    "brand click share", "asin click share", "click share", "brandclickshare", "asinclickshare", "clickshare",
])
_register("cart_add_share", [
    "加入购物车-asin份额", "加入购物车-品牌份额", "品牌加购份额", "asin加购份额", "加购份额",
    "加入购物车份额", "brand cart add share", "asin cart add share", "cart add share",
    "brandcartaddshare", "asinCartAddShare", "cartaddshare",
])
_register("purchase_share", [
    "购买量-asin份额", "购买量-品牌份额", "品牌购买份额", "asin购买份额", "购买份额",
    "brand purchase share", "asin purchase share", "purchase share",
    "brandpurchaseshare", "asinpurchaseshare", "purchaseshare",
])

_register("total_impressions", [
    "展示次数-总计", "展示量-总计", "展示-总计", "总展示次数", "展示总计",
    "impressions - total", "impressions total", "total impressions", "totalimpressions", "impressions",
])
_register("total_clicks", [
    "点击量-总计", "点击-总计", "总点击量", "点击总计",
    "clicks - total", "clicks total", "total clicks", "totalclicks",
])
_register("total_cart_adds", [
    "加入购物车-总计", "加购-总计", "总加购数", "加购总计",
    "cart adds - total", "cart adds total", "total cart adds", "totalcartadds",
])
_register("total_purchases", [
    "购买量-总计", "购买-总计", "总购买量", "购买总计",
    "purchases - total", "purchases total", "total purchases", "totalpurchases",
])

_register("own_impressions", [
    "展示次数-asin数量", "展示次数-品牌数量", "展示次数-asin", "展示次数-品牌",
    "品牌展示次数", "asin展示次数", "自有展示次数",
    "impressions - asin count", "impressions - brand count", "impressions asin count",
    "impressions brand count", "brand impressions", "asin impressions", "own impressions",
])
_register("own_clicks", [
    "点击量-asin数量", "点击量-品牌数量", "点击量-asin", "点击量-品牌",
    "品牌点击量", "asin点击量", "自有点击量",
    "clicks - asin count", "clicks - brand count", "clicks asin count", "clicks brand count",
    "brand clicks", "asin clicks", "own clicks",
])
_register("own_cart_adds", [
    "加入购物车-asin数量", "加入购物车-品牌数量", "加入购物车-asin", "加入购物车-品牌",
    "品牌加购数", "asin加购数", "自有加购数",
    "cart adds - asin count", "cart adds - brand count", "cart adds asin count",
    "cart adds brand count", "brand cart adds", "asin cart adds", "own cart adds",
])
_register("own_purchases", [
    "购买量-asin数量", "购买量-品牌数量", "购买量-asin", "购买量-品牌",
    "品牌购买量", "asin购买量", "自有购买量",
    "purchases - asin count", "purchases - brand count", "purchases asin count",
    "purchases brand count", "brand purchases", "asin purchases", "own purchases",
])

_register("official_ctr", ["点击率", "点击率ctr", "ctr", "click rate", "clickrate"])
_register("official_cart_rate", [
    "加入购物车次数率", "加入购物车率", "加购率", "cart add rate", "cartaddrate",
])
_register("official_purchase_rate", ["购买率", "purchase rate", "purchaserate"])

# ---- 美国站真实导出（冒号分组风格，如「曝光：曝光总量」「点击量：ASIN 份额 %」）----
# 精确注册，避免被关键词兜底误判（例如「加购占比」被认成「加购数量」）
_register("total_impressions", ["曝光：曝光总量", "曝光：总次数", "曝光总量"])
_register("own_impressions", ["曝光量：ASIN 计数", "曝光：ASIN 数量", "曝光量：ASIN 数量"])
_register("impression_share", ["曝光：ASIN 曝光占比 %", "曝光：ASIN 曝光占比", "曝光：ASIN 份额 %"])
_register("total_clicks", ["点击量：总次数", "点击量：总计"])
_register("click_share", ["点击量：ASIN 份额 %", "点击量：ASIN 份额", "点击量：ASIN 占比 %"])
_register("total_cart_adds", ["购物车添加：总数", "购物车添加：总计"])
_register("own_cart_adds", ["加购：ASIN 数量", "购物车添加：ASIN 数量"])
_register("cart_add_share", [
    "加入购物车：ASIN 加购占比 %", "加入购物车：ASIN 加购占比", "加入购物车：ASIN 份额 %",
])
_register("total_purchases", ["购买：下单总数", "购买：总计", "购买：总次数"])
_register("own_purchases", ["下单成交：ASIN 数量", "购买：ASIN 数量"])
_register("purchase_share", [
    "下单: ASIN 占比 %", "下单：ASIN 占比 %", "下单成交：ASIN 占比 %", "购买：ASIN 占比 %",
])
_register("official_purchase_rate", ["下单成交：成交转化率%", "下单成交：成交转化率 %"])

# 关键词兜底：份额类必须最先判。
# 原因：像「ASIN 加购占比」这种列名，若先命中「ASIN 加购」会被误判成数量列，
#      份额（0-100）当数量写进库会毁掉整列计算。所以先扫份额强信号词。
_SHARE_SIGNALS: list[tuple[str, list[str]]] = [
    ("impression_share", ["曝光占比", "曝光份额", "展示占比", "展示份额", "展示占有率", "impressionshare"]),
    ("click_share", ["点击份额", "点击占比", "clickshare"]),
    ("cart_add_share", ["加购占比", "加购份额", "cartaddshare"]),
    ("purchase_share", ["下单占比", "购买占比", "购买份额", "成交占比", "purchaseshare"]),
]

_FUZZY: list[tuple[str, list[str]]] = [
    ("total_impressions", ["曝光总量", "展示总量", "总计展示", "totalimpressions"]),
    ("total_clicks", ["点击总次数", "点击总计", "总计点击", "totalclicks"]),
    ("total_cart_adds", ["购物车添加总数", "加购总数", "总计加购", "totalcartadds"]),
    ("total_purchases", ["下单总数", "购买总数", "总计购买", "totalpurchases"]),
    ("own_impressions", ["asin计数", "asin数量", "品牌展示次数", "ownimpressions"]),
    ("own_clicks", ["asin数量", "品牌点击量", "ownclicks"]),
    ("own_cart_adds", ["asin数量", "品牌加购数", "owncartadds"]),
    ("own_purchases", ["asin数量", "品牌购买量", "ownpurchases"]),
    ("official_ctr", ["点击率", "ctr"]),
    ("official_cart_rate", ["加购率", "cartaddrate"]),
    ("official_purchase_rate", ["成交转化率", "购买率", "purchaserate"]),
    ("query_volume", ["搜索查询量", "查询量", "queryvolume"]),
    ("query_score", ["查询得分", "queryscore"]),
    ("search_query", ["搜索查询", "搜索词", "searchquery", "searchterm"]),
]


def match_column(name: Any) -> str | None:
    """把一个原始列名映射到标准名，识别不了返回 None。"""
    norm = normalize_header(name)
    if not norm:
        return None
    if norm in _ALIASES:
        return _ALIASES[norm]
    # 第一道：份额强信号，防"占比"被当数量
    for canonical, signals in _SHARE_SIGNALS:
        if any(normalize_header(sig) in norm for sig in signals):
            return canonical
    # 第二道：其余关键词
    for canonical, keywords in _FUZZY:
        if any(normalize_header(kw) in norm for kw in keywords):
            return canonical
    return None


def build_column_map(columns: list[Any]) -> tuple[dict[str, str], dict[str, str]]:
    """返回 (原始列名→标准名, 标准名→原始列名)。重复标准名取第一个。"""
    raw_to_std: dict[str, str] = {}
    std_to_raw: dict[str, str] = {}
    for col in columns:
        canonical = match_column(col)
        if canonical and canonical not in std_to_raw:
            raw_to_std[str(col)] = canonical
            std_to_raw[canonical] = str(col)
    return raw_to_std, std_to_raw
