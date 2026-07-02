# 面向企业问数场景的 Text2SQL Agent

一个面向结构化数据分析场景的 LangGraph 问数 Agent 项目。系统围绕“自然语言问题如何稳定转成可执行 SQL”展开，覆盖多路召回、上下文组装、SQL 校验与纠错、SSE 流式返回、全链路结构化观测，以及最小可用质量评测基线。

> 当前仓库聚焦企业问数场景下的 Agent 工程落地，重点补齐了运行时边界、事件协议、观测体系、检索选择策略、SQL 失败纠错链路与质量评测基线。

## 项目定位

很多“问数 Agent”项目停留在 Prompt 演示层：给一段 schema，调用一次模型，尝试直接生成 SQL。

这个项目更关注真实应用里必须解决的后端问题：

- 用户不会写 SQL，但希望直接用自然语言提问
- 表、字段、指标、字段取值分散在不同信息源里，不能只靠模型硬猜
- SQL 生成不是一次成败，而是一个包含召回、组装、校验、修复、执行的链路
- 问题排查不能只看最终报错，还需要知道请求在链路哪一层出了问题

因此，这个仓库的目标不是“展示模型会写 SQL”，而是把 retrieval-to-SQL 这条链路做成一个可运行、可观测、可评测、可继续迭代的 Agent 系统。

## 当前版本亮点

### 1. 多路召回先进入策略层，而不是直接堆给模型

系统将字段、指标、字段取值等检索结果汇总到 `retrieval_selection` 节点，在 SQL 生成前完成：

- 候选聚合
- 预算控制
- 冲突裁剪
- 上下文组装
- 结构化特征沉淀

这一步把“命中信息”转成“可直接服务 SQL 生成的 prompt context”，减少无关字段和冲突候选直接进入生成阶段的问题，比简单堆 schema 更可控。

### 2. SQL 链路具备失败感知与有界修复能力

系统已经具备：

- SQL 校验
- SQL 执行
- 失败分类
- 针对性修复
- 再校验
- 有界终止

也就是说，这不是“生成一条 SQL 然后听天由命”的链路，而是一个可以识别失败类型、决定是否继续修复、并在必要时及时停下的执行闭环。

### 3. 全链路可观测，不再是黑盒

项目围绕 `/api/query -> QueryService -> QueryRuntime -> graph` 建立了结构化观测能力：

- `request_id + event_id` 双键关联
- `progress / result / error / completed` 4 类统一事件协议
- console log + JSON log 双轨输出
- route / service / runtime 分层事件记录

这使得一次问数请求不再只是“最后成功或失败”，而是可以追踪到每一步发生了什么。

### 4. 已具备第一版质量基线，而不是只靠主观感觉调系统

项目已落地 Phase 09 最小质量评测集，覆盖：

- `core` 核心问数
- `multi` 多条件组合
- `ambig` 歧义问题
- `edge` 边界问题
- `adv` 对抗场景

当前基线结果来自 `30` 个离线问数场景，覆盖表选择、指标识别、上下文可接受性、首轮 SQL 可执行性与最终可接受结果：

| 指标 | 结果 |
|---|---:|
| 表命中率 | `97%` |
| 指标命中率 | `96.5%` |
| 上下文可接受率 | `97%` |
| 首轮成功率 | `93%` |
| 端到端成功率 | `90%` |
| 安全通过率 | `93%` |

详见：

- [docs/phase09_baseline_summary.md](docs/phase09_baseline_summary.md)
- [logs/phase09-baseline-report.clean.json](logs/phase09-baseline-report.clean.json)

## 技术栈

| 模块 | 技术 |
|---|---|
| Agent 编排 | `LangGraph` |
| 后端接口 | `FastAPI` / `SSE` |
| 元数据存储 | `MySQL` / `SQLAlchemy` |
| 数仓执行 | `MySQL` |
| 向量召回 | `Qdrant` |
| 全文检索 | `Elasticsearch` |
| Embedding | `TEI` / `BAAI/bge-large-zh-v1.5` |
| 日志与上下文 | `loguru` / `ContextVar` |
| 前端 | `React` / `Vite` / `Tailwind CSS` |
| 环境管理 | `uv` / `pnpm` / `Docker Compose` |

## 这次二开重点做了什么

如果你想快速理解这个项目当前版本的工程重点，最值得关注的是以下几条演进主线：

- **Phase 01**：抽离 `QueryRuntime`，把 `QueryService` 收敛为薄 SSE 适配层
- **Phase 02**：补齐 unit / contract / HTTP / smoke 护栏，锁定运行时边界
- **Phase 03**：统一 `EventEnvelope` 事件协议
- **Phase 04**：建立 route / service / runtime 全链路结构化观测
- **Phase 05-06**：引入 `retrieval_selection` 与召回信号聚合，解耦 SQL 生成前的信息选择
- **Phase 08**：建立 SQL failure-aware correction chain
- **Phase 09**：落地 30 场景最小质量评测基线

这些阶段共同定义了当前版本的核心能力边界，也构成了简历里可落地、可验证的项目主线。

## 项目结构

```text
repo-root/
├── app/
│   ├── agent/              # LangGraph 图、状态、上下文、检索选择、SQL 修复链
│   ├── api/                # FastAPI 路由、依赖注入、请求暴露
│   ├── clients/            # MySQL / Qdrant / Elasticsearch / Embedding 客户端
│   ├── core/               # 日志、request_id、公共上下文
│   ├── events/             # 统一事件协议与归一化逻辑
│   ├── observability/      # route / service / runtime 结构化观测
│   ├── repositories/       # MySQL / Qdrant / Elasticsearch 数据访问层
│   ├── runtime/            # QueryRuntime、builders、运行时装配
│   └── services/           # QueryService 与元数据构建服务
├── app/eval/               # Phase 09 评测场景、评分与 runner
├── conf/                   # app_config.yaml / meta_config.yaml
├── docker/                 # Docker Compose 与基础服务初始化
├── docs/                   # 阶段总结、规格、计划与架构图
├── frontend/               # React + Vite 前端
├── logs/                   # 评测基线结果与运行日志
├── prompts/                # SQL 生成 / 修复 / 过滤 Prompt
├── scripts/                # 初始化、本地启动、元数据构建脚本
├── tests/                  # runtime / route / service / observability / eval 测试
├── main.py
└── pyproject.toml
```

## 快速开始

### 1. 环境准备

- Python `>= 3.14`
- `uv`
- Docker 与 Docker Compose
- Node.js
- `pnpm` 或 `corepack`

### 2. 克隆仓库

当前 GitHub 仓库地址如下：

```bash
git clone https://github.com/fengyede79/shopkeeper-agent.git
cd shopkeeper-agent
```

> 说明：GitHub 仓库名当前仍为 `shopkeeper-agent`，但仓库首页说明、工程演进重点与对外定位均以当前版本的“企业级智能问数 Agent”为准。

### 3. 配置大模型密钥

复制环境变量模板：

```bash
cp .env.example .env
```

写入你的模型密钥：

```env
LLM_API_KEY=your_real_api_key
```

### 4. 准备 Embedding 模型

```bash
uv run hf download BAAI/bge-large-zh-v1.5 --local-dir docker/embedding/bge-large-zh-v1.5
```

### 5. 一次性初始化

```bash
powershell -ExecutionPolicy Bypass -File scripts/init-dev.ps1
```

这个脚本会自动完成：

- 后端依赖安装
- 前端依赖安装
- Docker 基础服务启动
- 元数据知识库构建
- 本地初始化状态记录

### 6. 日常启动

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1
```

可选模式：

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendOnly
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -FrontendOnly
```

如果默认端口冲突，可以指定新的探测起点：

```bash
powershell -ExecutionPolicy Bypass -File scripts/start-dev.ps1 -BackendPort 8010 -FrontendPort 5180
```

## 评测与验证

### 核心基线总结

```bash
type docs/phase09_baseline_summary.md
```

### 查看基线 JSON 报告

```bash
type logs/phase09-baseline-report.clean.json
```

### 关键链路测试

```bash
uv run pytest tests/observability/test_query_observability.py tests/runtime/test_query_runtime.py tests/services/test_query_service.py tests/api/test_query_route.py tests/api/test_query_route_errors.py -q
```

## 你能从这个仓库看到什么

这个仓库尤其适合下面几类场景：

- 想看一个 Text2SQL Agent 如何把检索、上下文构造、SQL 校验修复和接口暴露串成完整后端链路
- 想学习 LangGraph 在结构化数据问答场景中的落地方式
- 想理解 Qdrant、Elasticsearch、MySQL 如何在同一条 Agent 链路里协作
- 想看一个项目如何从“能跑通”逐步演进到“可观测、可评测、可继续优化”

## 来源说明

本仓库当前展示、运行方式、评测基线与工程演进重点，均以本项目当前版本为准。
