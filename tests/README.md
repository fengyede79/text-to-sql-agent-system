# 测试集

本目录包含项目的分层测试，采用四层验证模型保护 Phase 1 重构后的架构边界。

## 四层验证模型

```
tests/
├── runtime/              # ① 边界单元测试 — QueryRuntime / builders
├── services/             # ① 边界单元测试 — QueryService SSE 适配层
├── contracts/            # ② 契约测试 — State / Context / SSE 格式锁
├── api/                  # ③ HTTP 回归测试 — /api/query 路由级覆盖
├── connectivity/         # ④ 冒烟测试 — 服务可达性检查
├── repository/           # ④ 冒烟测试 — 仓储级真实检索
├── integration/          # ④ 冒烟测试 — 多组件端到端流程
└── llm/                  # ④ 冒烟测试 — LLM 调用链
```

---

## ① 边界单元测试（Boundary Unit Tests）

**目的**：保护 Phase 1 引入的内部边界（QueryRuntime、QueryService、builders、lazy exports）

**何时运行**：每次本地重构迭代，**无需 Docker 或任何外部服务**

```bash
uv run pytest tests/runtime/ tests/services/ tests/runtime/test_builders.py -q
```

**包含**：
- `tests/runtime/test_query_runtime.py` — QueryRuntime 状态构建、上下文组装、懒加载、异常传播、缓存复用
- `tests/runtime/test_builders.py` — builder 轻量导入、lazy exports、依赖传递
- `tests/services/test_query_service.py` — SSE 消息序列化、异常包装、partial-stream failure、非标准值序列化

---

## ② 契约测试（Contract Tests）

**目的**：显式锁定内部接口的结构假设，防止键名漂移或静默膨胀

**何时运行**：每次涉及 State / Context / SSE 格式的改动

```bash
uv run pytest tests/contracts/ -q
```

**包含**：
- `tests/contracts/test_runtime_contracts.py`
  - `QueryInputState` 键集合恰好是 `{"query"}`
  - `DataAgentContext` 恰好包含 6 个依赖键
  - `embedding_client` 注解保持 Protocol 类型
  - SSE 帧格式 `data: ...\n\n`
  - error 事件必须含 `type` + `message`

---

## ③ HTTP 回归测试（HTTP Regression Tests）

**目的**：保护 `/api/query` 公开路径的路由级行为

**何时运行**：修改路由层、依赖组装或中间件后

```bash
uv run pytest tests/api/ -q
```

**包含**：
- `tests/api/test_query_route.py` — happy-path SSE 流式响应
- `tests/api/test_query_route_errors.py` — 错误路径 SSE 行为（服务失败 → error event）

---

## ④ 冒烟测试（Real-Dependency Smoke Tests）

**目的**：回答"真实基础设施还活着吗？"——不是主要回归机制

**何时运行**：环境搭建后、部署前确认基础设施可用

> **前提**：以下测试均需要 Docker 服务运行（Qdrant、Elasticsearch、MySQL），部分还需要 Embedding 服务和 LLM API Key。

### connectivity/ — 服务可达性

```bash
uv run python -m tests.connectivity.test_embedding_service
uv run python -m tests.connectivity.test_es_service
uv run python -m tests.connectivity.test_qdrant_service
```

| 文件 | 需要 Docker | 需要 Embedding | 需要 LLM Key |
|------|:-----------:|:--------------:|:------------:|
| `test_embedding_service.py` | ✅ | ✅ | ❌ |
| `test_es_service.py` | ✅ | ❌ | ❌ |
| `test_qdrant_service.py` | ✅ | ❌ | ❌ |

### repository/ — 仓储级真实检索

```bash
uv run python -m tests.repository.test_es_search
uv run python -m tests.repository.test_qdrant_search
```

| 文件 | 需要 Docker | 需要元数据索引 | 需要 Embedding |
|------|:-----------:|:------------:|:--------------:|
| `test_es_search.py` | ✅ | ✅ | ❌ |
| `test_qdrant_search.py` | ✅ | ✅ | ✅ |

### integration/ — 多组件端到端流程

```bash
uv run python -m tests.integration.test_embedding_retrieval
uv run python -m tests.integration.test_complete_recall_column
```

| 文件 | 需要 Docker | 需要元数据索引 | 需要 Embedding | 需要 LLM Key |
|------|:-----------:|:------------:|:--------------:|:------------:|
| `test_embedding_retrieval.py` | ✅ | ✅ | ✅ | ❌ |
| `test_complete_recall_column.py` | ✅ | ✅ | ✅ | ✅ |

### llm/ — LLM 调用链

```bash
uv run python -m tests.llm.test_llm_chain
```

| 文件 | 需要 LLM Key |
|------|:------------:|
| `test_llm_chain.py` | ✅ |

---

## 快速参考

```bash
# 日常重构反馈（无需 Docker，秒级完成）
uv run pytest tests/runtime/ tests/services/ tests/contracts/ tests/api/ -q

# 完整验证（含冒烟层，需要真实服务）
uv run pytest tests/runtime/ tests/services/ tests/contracts/ tests/api/ -q
uv run python -m tests.connectivity.test_qdrant_service
uv run python -m tests.repository.test_qdrant_search
uv run python -m tests.integration.test_embedding_retrieval
```
