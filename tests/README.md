# 测试集

本目录包含项目的分层测试，用于验证各组件和流程的正确性。

## 目录结构

```
tests/
├── connectivity/          # 基础设施连通性测试
│   ├── test_embedding_service.py    # Embedding 服务能否连通
│   ├── test_es_service.py           # Elasticsearch 服务能否连通
│   └── test_qdrant_service.py       # Qdrant 服务能否连通
├── llm/                   # LLM 调用链测试
│   └── test_llm_chain.py            # Prompt + LLM + Parser 能否跑通
├── repository/            # 仓储层功能测试
│   ├── test_es_search.py            # ES 全文检索功能
│   └── test_qdrant_search.py        # Qdrant 向量检索功能
└── integration/           # 集成流程测试
    ├── test_embedding_retrieval.py      # Embedding + Qdrant 多关键词检索
    └── test_complete_recall_column.py   # LLM + Embedding + Qdrant 完整召回
```

## 测试层级说明

### 1. connectivity/ — 连通性测试

**目的**：验证 Docker 容器中的服务是否正常运行

**何时运行**：项目启动后、开发前，确认环境 OK

**运行方式**：
```bash
# 从项目根目录运行
uv run python -m tests.connectivity.test_embedding_service
uv run python -m tests.connectivity.test_es_service
uv run python -m tests.connectivity.test_qdrant_service
```

### 2. llm/ — LLM 调用链测试

**目的**：验证 Prompt 加载 → LLM 调用 → JSON 解析 链路正常

**何时运行**：修改 Prompt 或切换模型后

**运行方式**：
```bash
uv run python -m tests.llm.test_llm_chain
```

**注意**：需要网络访问百炼 API，会消耗 token

### 3. repository/ — 仓储层测试

**目的**：验证 Repository 的检索功能（阈值、返回格式等）

**何时运行**：修改 Repository 代码后

**运行方式**：
```bash
uv run python -m tests.repository.test_es_search
uv run python -m tests.repository.test_qdrant_search
```

**前提**：需要先运行 `build_meta_knowledge.py` 构建索引数据

### 4. integration/ — 集成流程测试

**目的**：验证多个组件串联后的完整流程

**何时运行**：修改节点逻辑后、上线前

**运行方式**：
```bash
uv run python -m tests.integration.test_embedding_retrieval
uv run python -m tests.integration.test_complete_recall_column
```

## 测试依赖关系

```
connectivity（服务活着）
    ↓
llm（LLM 能调通）
    ↓
repository（检索功能正常）
    ↓
integration（完整流程跑通）
```

建议按此顺序执行测试，确保每一层都正常后再进入下一层。
