# Semantic Plan 第一轮微调设计

## 目的

在完成训练准备阶段之后，正式启动 Semantic Plan 模型的第一轮监督微调（SFT），产出一个可调用、可评估、可复盘的模型工件。

这一阶段的目标不是“立刻接入主链路”，也不是“追求最终最佳效果”，而是完成第一轮真实训练闭环：

```text
训练数据 bundle
-> 训练配置
-> 第一轮 SFT
-> 导出模型工件
-> 离线评估
-> 结果复盘
```

这一步的价值在于把项目从“训练前准备”推进到“已经有第一版微调模型”，为后续 shadow mode 和 V1.1 接入提供真实基础。

## 在路线图中的位置

这是修正后路线图中的 **Phase 5: Fine-Tuning**。

它发生在：

1. contract foundation 之后
2. dataset foundation 之后
3. scorer / baseline 之后
4. training preparation 之后

它先于：

6. shadow mode runtime integration
7. V1.1 retrieval enhancement

## 前置条件

启动第一轮微调之前，必须已经具备以下条件：

### 1. 数据前提

- 第一轮训练数据 bundle 已冻结
- `train/dev/test` 使用规则已锁定
- 训练数据只包含 approved 的 gold / accepted augmented 数据
- `dev/test` 仍然是人工审核稳定集

### 2. 配置前提

- 第一轮训练 config 已冻结
- base model 已明确
- output directory 已明确
- run manifest / dataset manifest 已明确

### 3. 评估前提

- scorer 可正常运行
- baseline 可重复得到
- 训练后模型输出可以映射到现有 scorer 输入格式

如果这些条件没有满足，就不应启动本阶段。

## 当前上下文

项目当前已经具备：

- `SemanticPlan` 契约与 validator
- gold 数据基础（约 150 条量级）
- scorer / eval runner / baseline
- 训练准备阶段所需的 bundle / config / artifact layout / pre-run gate 设计

项目当前尚不具备：

- 第一版真实微调模型工件
- 与 runtime 相连的 semantic planner client
- shadow mode 运行记录
- `extract_keywords` 的语义增强接入

因此，本阶段的定位必须非常清楚：

**先拿到第一版模型，再谈 runtime。**

## 目标

本阶段结束时，项目应能明确给出：

1. 第一轮训练使用了什么数据
2. 第一轮训练使用了什么配置
3. 训练产出了什么工件
4. 训练后模型在离线 semantic-plan 评估中表现如何
5. 第一轮训练是否值得进入 shadow mode

换句话说，本阶段的完成标志不是“模型效果完美”，而是：

```text
第一轮训练已完成
第一版工件已导出
离线评估已完成
结果可复盘
```

## 范围

### 本阶段包含

- 冻结第一轮训练 bundle
- 冻结训练配置
- 运行第一轮 SFT
- 导出 checkpoint / adapter / model artifact
- 运行训练后离线评估
- 输出 run metadata、训练指标和评估摘要
- 做第一轮训练复盘

### 本阶段不包含

- runtime shadow mode 接入
- `extract_keywords` 接入 semantic keywords
- LangGraph 改造
- retrieval 策略改造
- SQL 链路改造
- 第二轮及以上训练迭代
- 超参搜索系统
- 多模型大规模对比实验平台

## 设计原则

### 1. 第一轮训练优先验证流程健康

第一轮微调的核心目标是验证：

- 数据是否真的可训
- 输出是否真的收敛到 `SemanticPlan` JSON
- scorer 是否真的能区分训练前后差异
- 工件是否真的能被后续步骤消费

它不是最终优化轮。

### 2. 可复盘优先于极限调参

如果第一轮训练成功但缺乏清晰记录，那么这轮训练的价值会大幅下降。

因此必须优先保证：

- dataset manifest 清楚
- training config 清楚
- 训练日志清楚
- 导出工件清楚
- 评估结果清楚

### 3. 模型输出仍然必须服从契约

训练完成后，模型并不自动获得“可信”资格。

即使是微调模型，后续也仍要经过：

- JSON 提取
- schema 校验
- fail-closed parser
- scorer 验证

本阶段不会因为模型是“自己训出来的”就放松契约要求。

### 4. 第一轮评估只看离线语义表现

本阶段只评估 semantic plan 层：

- parse_valid
- schema_valid
- action/intent
- metrics / dimensions / filters
- time_range
- comparison
- retrieval_queries
- overall

本阶段不把 SQL 执行质量作为训练成败的直接判断标准。

## 本阶段交付物

本阶段需要产出 6 类交付物。

### A. 第一轮训练 run manifest

记录这次训练运行的身份信息。

应至少包含：

- run_id
- run_name
- timestamp
- git commit
- operator / note
- base model
- dataset manifest path
- training config path

### B. 第一轮训练配置快照

训练运行时使用的 resolved config。

必须可追溯，不允许只保留“模板 config”。

### C. 第一轮模型工件

至少包含以下之一：

- adapter
- LoRA 权重
- merged checkpoint
- inference-ready 导出目录

本阶段不强制规定最终部署形态，但必须产出后续可调用工件。

### D. 训练过程指标

至少保留：

- training loss
- eval loss（如有）
- 关键 step/epoch 指标
- 保存点信息

### E. 训练后离线评估报告

必须使用现有 semantic-plan scorer 输出：

- JSON 报告
- Markdown 摘要

至少覆盖 `dev`，必要时再覆盖 `test`。

### F. 第一轮复盘摘要

复盘内容应回答：

1. 训练是否成功完成
2. 工件是否可用
3. 相比 baseline，哪些维度提升了
4. 哪些维度仍然薄弱
5. 下一轮更像数据问题、训练问题，还是目标定义问题

## 训练数据设计

### 第一轮训练数据来源

第一轮训练只允许使用：

- `train_seed`
- accepted augmented 数据

### dev / test 使用规则

- `dev`：训练中可用于离线验证与 checkpoint 选择
- `test`：保留为更正式的训练后检查，不参与训练

### 第一轮数据规模建议

第一轮不要求达到最终最大规模。

推荐目标：

```text
第一轮 accepted train pool: 800-1000 样本
```

这包括：

- gold train seed
- accepted augmented 批次

如果还没达到这个规模，本阶段可以允许：

- 先以较小但合规的数据量做 pipeline 验证 run

但这类运行应被明确标记为：

```text
pilot run / dry run
```

而不是正式第一轮结果。

## 训练输入输出格式

### Source Record

训练源记录继续沿用 canonical dataset JSON：

- `sample_id`
- `input`
- `output`
- `tags`
- `source`
- `review`

### Model-Facing Input

模型输入应为：

```text
用户原始 query
```

### Model-Facing Target

模型目标应为：

```text
严格 JSON SemanticPlan
```

要求：

- 不带自然语言解释
- 不带 markdown fence
- 不带注释
- 可直接进入 Step 1 validator

### 不进入模型文本的字段

以下字段保留在数据管理与 manifest 中，但不必进入模型训练文本：

- `sample_id`
- `tags`
- `source`
- `review`

## 训练配置设计

第一轮训练配置应至少锁定以下字段：

- `run_name`
- `base_model`
- `dataset_manifest`
- `train_file`
- `dev_file`
- `test_file`
- `max_seq_len`
- `per_device_batch_size`
- `gradient_accumulation_steps`
- `learning_rate`
- `num_train_epochs`
- `warmup_ratio`
- `weight_decay`
- `eval_steps`
- `save_steps`
- `logging_steps`
- `seed`
- `output_dir`

第一轮训练不要求找到最终最优超参，但必须让这些字段：

- 有明确值
- 有明确含义
- 有明确保存位置

## 工件目录设计

推荐 run 目录结构：

```text
training/semantic_plan/
  runs/
    semantic-plan-sft-v1/
      manifest.json
      dataset_manifest.json
      training_config.yaml
      checkpoints/
      exports/
      metrics/
      eval/
```

### 要求

每次第一轮正式 run 至少应留下：

- manifest
- dataset manifest
- resolved config
- 可定位 checkpoint / export
- 训练指标
- 训练后评估结果

## 离线评估设计

### 评估对象

训练后模型的原始输出必须先经过：

- JSON 提取
- `parse_semantic_plan()`
- schema 校验

再进入 scorer。

### 评估维度

必须保留当前 scorer 的主要结构：

- parse valid rate
- schema valid rate
- action_intent
- metrics
- dimensions
- filters
- time_range
- comparison
- missing_slots
- risk_flags
- retrieval_queries
- overall

### 对比对象

至少需要和以下对象对比：

1. gold-as-prediction baseline
2. degraded baseline
3. 如有可能，训练前 base model 的同口径预测结果

### 第一轮成功判据

第一轮不要求所有指标都大幅领先，但至少应满足：

- 输出大部分可解析
- schema 合法率不能过低
- `action/intent` 不能出现系统性崩坏
- `retrieval_queries` 不能出现明显 SQL 泄漏或 physical schema 泄漏
- overall 相比弱 baseline 应有可解释提升

## Go / No-Go 规则

### 可以启动训练

当以下条件满足时：

- 数据 bundle 已冻结
- 训练 config 已冻结
- run 目录约定已明确
- pre-run gate 已通过

### 不应启动训练

出现以下任一情况时：

- accepted augmented 数据仍然混有 pending/rejected 样本
- dev/test 尚未固定
- 训练格式还在摇摆
- config 仍然只是口头约定
- 工件输出路径不明确

## 训练后决策规则

第一轮训练完成后，不直接默认进入主链路。

训练后只允许两种合理决策：

### 1. 进入下一阶段

如果工件稳定、离线评估合理，则进入：

**Phase 6: shadow mode runtime integration**

### 2. 留在训练侧继续修正

如果训练效果不可靠，则回到：

- 数据扩充
- 标签质量修正
- 训练配置修正

但仍然停留在 offline 侧，不提前接 runtime。

## 非目标重申

本阶段不保证：

- 第一轮模型已经足够上线
- 第一轮模型已经优于所有 baseline
- 第一轮模型已经值得介入真实 retrieval
- 第一次训练就达到最终项目目标

本阶段只保证：

**第一轮真实微调已经发生，并且结果可评、可查、可复盘。**

## 交付总结

本阶段的真正输出不是“一个抽象的训练计划”，而是：

1. 第一轮真实训练已执行
2. 第一版模型工件已产出
3. 离线评估已完成
4. 结果是否进入 shadow mode 已有依据

这就是 Semantic Plan 项目从准备期进入真实模型阶段的分水岭。
