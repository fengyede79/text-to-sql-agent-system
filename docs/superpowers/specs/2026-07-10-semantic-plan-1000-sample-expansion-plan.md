# Semantic Plan 1000+ 正式训练数据扩建方案

## 目标

在不改动当前 150 条 pilot 数据的前提下，准备正式第一轮 SFT 所需的 `first_run_v1` 数据方案。

目标规模：

- train: >=1000 条 approved / accepted 样本
- dev: 继续使用稳定人工集，不混入自动扩增样本
- test: 继续使用稳定人工集，不混入自动扩增样本

## 不做什么

- 不直接生成数据
- 不把 pending/rejected 样本放入 train
- 不把 augmented 样本放入 dev/test
- 不为了凑数量放宽 SemanticPlan validator

## 数据组成

正式 `first_run_v1/train.jsonl` 应由两部分组成：

1. `train_seed_v1.jsonl`
   - 当前 100 条人工 gold train seed
2. accepted augmented batches
   - 目标至少 900 条
   - 每批建议 100-150 条
   - 每条必须带 `review.review_status = "approved"` 或等价 accepted 状态

## 推荐批次结构

| Batch | 目标数量 | 重点覆盖 |
|-------|----------|----------|
| batch_001_core_metrics | 120 | 销售额、订单量、客单价、退款、利润 |
| batch_002_time_range | 120 | 最近 N 天、本周、本月、同比、环比 |
| batch_003_filters | 120 | 门店、商品、类目、渠道、地区过滤 |
| batch_004_ranking | 120 | top/bottom、排名、最多/最少 |
| batch_005_comparison | 120 | 同比、环比、门店对比、类目对比 |
| batch_006_missing_slots | 100 | 缺时间、缺指标、缺对象的澄清类 |
| batch_007_security | 100 | SQL 注入、越权、敏感信息、非查询请求 |
| batch_008_ambiguity | 100 | 多义指标、多义时间、多义对象 |
| batch_009_retrieval_queries | 100 | 检索词覆盖和业务别名 |

目标合计：1000 条以上，其中 train seed 100 条，augmented accepted 至少 900 条。

## 单条样本验收标准

每条样本必须满足：

- JSONL 一行一条
- 包含 `sample_id`、`input`、`output`、`tags`、`source`、`review`
- `output` 能通过 `SemanticPlan.model_validate`
- `review.review_status` 为 `approved`
- `retrieval_queries` 不包含 SQL、物理表名、物理列名
- `action` 和 `intent` 匹配
- `confidence` 是 0 到 1 之间的有限数字

## 批次验收标准

每个 batch 必须满足：

- validator pass rate = 100%
- duplicate input rate <= 5%
- 抽样人工复核通过率 >= 95%
- 没有系统性标签漂移
- 没有明显模板重复刷量
- 至少包含一份 batch audit JSON

## first_run_v1 Go / No-Go

可以进入正式第一轮训练的条件：

- `first_run_v1/train.jsonl` >= 1000 条
- `first_run_v1/dev.jsonl` 与 pilot dev 来源一致或为人工稳定扩展集
- `first_run_v1/test.jsonl` 与 pilot test 来源一致或为人工稳定扩展集
- `bundle_manifest.json` 记录所有来源、数量、审核状态和生成时间
- 所有样本 validator pass
- 所有 batch audit 通过

不能进入正式第一轮训练的条件：

- train 数量不足 1000
- accepted pool 混有 pending/rejected
- dev/test 混入 augmented 样本
- retrieval_queries 出现系统性 SQL/physical schema 泄漏
- 某一类模板占比过高，导致覆盖明显失衡
