# V2 四阶段升级说明与使用指南

本次升级在保持原有 299 项离线单测与核心 API 契约向后兼容的前提下，一次性补齐了四个阶段的工程与产品能力。

## 改动清单

### 第一阶段：仓库清理、Bug 修复与工程底座
- **清理仓库杂项与隐私文件**：移除了根目录下的 `resume/`、`self-learning/`、`tmp_query.json`、`tmp_query_check.json`。
- **配置脱敏与只读账号**：更新 `.env.example`、`conf/app_config.yaml`、`docker/docker-compose.yaml`，支持环境变量注入数据库账号密码；新增 `docker/mysql/02_readonly_user.sql` 创建数仓只读账号 `dw_reader`。
- **运行时 Bug 修复与数据库加固**：
  - 修复 `app/agent/nodes/run_sql.py` 异常分支误发 `status: "success"` 的 Bug，改为 `status: "error"`。
  - `app/clients/mysql_client_manager.py` 开启 `pool_pre_ping=True` 与 `pool_recycle=1800`。
  - `app/repositories/mysql/dw/dw_mysql_repository.py` 增加 MySQL `MAX_EXECUTION_TIME` + `asyncio.wait_for` 双层查询超时保护。
  - `app/security/query_intent.py` 修复英文复合敏感标识符（如 `user_passwords`、`api_keys`、`credentials`）的预检漏判问题。
  - `main.py` 新增 CORS 中间件，并在所有 HTTP 响应头透传 `X-Request-ID`。
- **CI / Docker / 跨平台**：新增 `.github/workflows/ci.yml`、`Dockerfile`、`frontend/Dockerfile`、`Makefile`。

### 第二阶段：多轮会话、澄清闭环与前端可视化
- **多轮会话与澄清闭环**：新增 `app/runtime/session_store.py`（支持内存与 SQLite 持久化）和 `app/runtime/query_rewriter.py`（自动将澄清回复与上一轮问题合并，并支持 BI 追问下钻改写）；新增 `/api/sessions` 会话管理接口。
- **零延迟结果分析与图表推荐**：新增 `app/runtime/result_analyzer.py`，自动推断 `kpi / bar / line / pie / table` 图表规范并生成自然语言摘要。
- **前端体验全面升级**：
  - 新增 `frontend/src/components/ResultChart.tsx`（零依赖响应式 SVG 图表，支持 KPI、柱状图、折线图、占比图）。
  - 升级 `ResultTable.tsx`：支持图表/表格一键切换、查看与复制执行 SQL、一键导出中文无乱码 CSV（UTF-8 BOM）、缓存命中与行级权限标识。
  - 升级 `App.tsx` 与 `MessageBubble.tsx`：支持多会话持久化切换、自动透传 `session_id`、澄清问题一键填入回复。

### 第三阶段：SemanticPlan 结构化槽位直连与元数据自动发现
- **结构化槽位直连检索**：升级 `app/agent/semantic_keyword_provider.py` 与 `extract_keywords.py`，将 `SemanticPlan` 中的 `metric_queries / dimension_queries / filter_values / time_hints` 结构化透传到 `recall_metric.py`、`recall_column.py`、`recall_value.py` 优先检索，直击 `filter_binding` 短板。
- **元数据自动同步工具**：新增 `app/scripts/sync_schema_metadata.py`，支持连接任意 MySQL/PostgreSQL 自动拉取表结构、注释与枚举样例值。

### 第四阶段：企业级 RBAC/RLS、角色隔离缓存与可观测性
- **RBAC + 行级权限（RLS）**：新增 `app/security/rbac.py`，支持表/列级权限过滤与基于 `sqlglot` AST 的 `WHERE` 行级条件自动注入，并集成至 `check_sql_safety.py`（默认在 `conf/app_config.yaml` 中 `rbac.enabled: false`，开启即生效）。
- **角色隔离语义/精确缓存**：新增 `app/runtime/query_cache.py`（TTL + LRU + 按 RBAC 角色隔离），集成至 `QueryRuntime`。
- **运行时可观测性指标**：新增 `app/observability/metrics.py` 与 `GET /api/observability/metrics` 接口，实时暴露请求数、成功率、缓存命中率与 P50/P95 延迟。

---

## 本地使用步骤

### 方式一：使用 `.patch` 补丁应用到现有 Git 仓库（推荐）
```bash
git apply text-to-sql-agent-system-v2-upgrade.patch
git status
uv run pytest -q
pnpm --dir frontend run lint && pnpm --dir frontend run build
```

### 方式二：直接使用完整 `.zip` 压缩包
下载 `text-to-sql-agent-system-v2-upgraded.zip` 解压后：
```bash
cp .env.example .env
# 在 .env 中填入你的 LLM_API_KEY
uv sync
uv run pytest -q
```

### 重要提醒：彻底清除 GitHub 历史中的个人简历文件
压缩包与补丁已删除当前工作区的 `resume/` 目录，但如果你的公开 GitHub 仓库历史提交里曾包含简历 PDF/HTML，建议在本地运行一次历史清理后强推：
```bash
pip install git-filter-repo
git filter-repo --invert-paths --path resume/
git push origin --force --all
```
