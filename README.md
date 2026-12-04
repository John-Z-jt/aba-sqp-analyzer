# ABA / SQP 周报分析器

把每周的亚马逊「搜索查询绩效」（Search Query Performance，SQP）报表上传后自动二次加工、入库，并按搜索词做周与周对比。

定位：**数据摆清楚，判断留给人**。工具负责清洗、对齐、计算、并排展示，不替你下"该不该调广告"的结论。

---

## 为什么要做二次加工

官方 SQP 报表里有两个坑，这个工具把它处理掉了：

1. **官方 Rate 列的分母是"搜索查询量"，不是漏斗上一环节**。
   - 官方 `点击率 = 点击 ÷ 搜索查询量`、`加购率 = 加购 ÷ 搜索查询量`
   - 这不能当漏斗转化率用。本工具把它们存成 `官方点击率(÷搜索量)` 仅作参照。
2. **真正的漏斗转化率要用 Count 自己算**（分母=上一环节）：
   - 全站点击率 = 全站点击 ÷ 全站展示
   - 全站加购率 = 全站加购 ÷ 全站点击
   - 全站加购转购买 = 全站购买 ÷ 全站加购
   - 自有（品牌/ASIN）同款三率

份额（展示/点击/加购/购买）是官方直接给的，**不重算、不做自然/广告拆分**（SQP 本身不区分流量来源）。

---

## 功能

- **上传**：Excel / CSV，自动识别列名（中文/英文、品牌视图/ASIN视图），识别不全可手动校准搜索词列
- **列名诊断**：上传后展示"识别到哪些列、哪些没识别、哪些份额缺失"
- **二次加工**：自动算 6 个漏斗转化率；inf/NaN 写库前转 NULL
- **周对比**：多选周期、按词筛选、宽表并排、可排序可隐藏列、断崖自动标注（比值 < 0.7）
- **环比**：最新周 vs 上一周，涨红跌绿（A股习惯配色）
- **数据管理**：查看/删除已入库周期；同周期重传自动取最新

---

## 快速开始（本地）

```bash
# 用带 pandas/streamlit 的 Python 环境
streamlit run app.py
```

自测（验证两种列结构的清洗、入库、去重链路）：

```bash
python scripts/selftest.py
```

---

## 真实表格列名校准（重要）

自动识别覆盖了官方中英文列名，但如果你手上的导出表格列名特殊，需要校准：

1. 上传后在「列名识别结果」展开区看 `已识别` / `未识别`
2. 若"搜索词"列没识别出来，页面会出现下拉框让你手动指定
3. 若其他列（如份额、Count）识别错了，编辑 `sqp/columns.py` 的 `_ALIASES` 或 `_FUZZY`：
   - 精确列名 → 加到 `_register(...)` 的别名列表
   - 关键词 → 加到 `_FUZZY` 列表（`normalize_header` 会去掉空格/括号/分隔符再匹配）

内部标准列名见 `sqp/columns.py` 的 `STD`。拿到你的真实表格后，发给我即可完成校准。

---

## 上云 / 给组员用

### 存储

复用广告诊断助手的 Turso 配置，无需重新申请数据库。两种方式任选：

**方式 A：环境变量**（本地 / 自建服务器）
```
TURSO_DATABASE_URL=libsql://xxx.turso.io
TURSO_AUTH_TOKEN=xxx
```

**方式 B：Streamlit Cloud Secrets**（推荐给组员用）

Streamlit Cloud → App Settings → Secrets，粘贴下面这段（**直接复用广告诊断助手那份配置，三个账号不用改**）：

```toml
[turso]
auth_token = " eyJ..."   # group token，所有库共用；若下面 tokens 每个 ID 都填了，这行可省略

[turso.databases]
alice = "libsql://ad-history-alice-yourorg.aws-us-east-1.turso.io"
bob   = "libsql://ad-history-bob-yourorg.aws-us-east-1.turso.io"
carol = "libsql://ad-history-carol-yourorg.aws-us-east-1.turso.io"

[turso.tokens]
alice = "eyJ..."
bob   = "eyJ..."
carol = "eyJ..."
```

三个 ID 各连各的 Turso 数据库，数据完全隔离。`turso.databases` 的 key 就是页面侧边栏"使用者 ID"要填的值（alice / bob / carol）。

> 不配 Secrets 时自动走本地 SQLite，数据存在沙箱里、重启会丢——仅适合本地测试。

### 部署到 Streamlit Cloud

1. 本仓库已在 GitHub：`https://github.com/John-Z-jt/aba-sqp-analyzer`
2. 打开 [share.streamlit.io](https://share.streamlit.io) → New app → 选这个仓库、分支 main、主文件 `app.py`
3. 点 Advanced settings → Secrets，粘贴上面那段 `[turso]` 配置
4. Deploy。首次连接会自动建表（`CREATE TABLE IF NOT EXISTS`），不用去 Turso 后台手动建

依赖已在 `requirements.txt`，Streamlit Cloud 会自动安装。

---

## 目录结构

```
aba-sqp-analyzer/
├── app.py                    # Streamlit 主页面
├── requirements.txt
├── auth/
│   └── user_context.py       # 多用户 ID
├── db/
│   ├── turso_http.py         # Turso HTTP 客户端（复用原项目，含 inf/NaN 处理）
│   ├── turso_config.py       # 配置读取
│   └── database.py           # 双后端连接 + 表结构
├── sqp/
│   ├── columns.py            # 列名映射（核心，校准改这里）
│   ├── processor.py          # 清洗 + 二次加工
│   └── storage.py            # 入库 + 周对比查询 + 去重
├── scripts/
│   ├── selftest.py           # 自测
│   └── sample_data/          # Skill 简化样本
└── data/                     # 本地 SQLite（用户隔离）
```

---

## 设计取舍

- **独立新项目**：不塞进广告诊断助手，避免上传区和导航耦合
- **只做链接视角**：SQP 诊断对象是链接的转化路径，不是广告；广告只在"曝光份额低"这一环有介入空间
- **不做自然/广告份额拆分**：SQP 数据源不支持（口径不同，相减无业务含义）
- **不做排名代理**：第三方插件（卖家精灵/Helium10）能精确追踪排名，份额代理是退而求其次
