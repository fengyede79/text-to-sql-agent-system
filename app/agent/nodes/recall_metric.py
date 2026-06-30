"""
指标召回节点

负责根据用户问题从指标向量知识库中召回候选指标
它帮助 Agent 把“销售额 转化率 客单价”等业务表达映射到已定义指标
实现路径和字段召回类似：关键词扩展 -> Embedding -> Qdrant 相似度检索 -> MetricInfo 去重
"""

from dataclasses import asdict, replace

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.recall_result_types import merge_recall_hit
from app.agent.state import DataAgentState
from app.core.log import logger
from app.entities.metric_info import MetricInfo
from app.prompt.prompt_loader import load_prompt


async def recall_metric(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回和用户问题语义相关的业务指标"""

    writer = runtime.stream_writer
    step = "召回指标信息"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # query 用于让 LLM 生成指标层检索词，keywords 来自上游的通用关键词抽取
        query = state["query"]
        keywords = state["keywords"]
        # 指标召回使用向量检索，需要 Embedding 客户端和指标 Qdrant 仓储配合
        embedding_client = runtime.context["embedding_client"]
        metric_qdrant_repository = runtime.context["metric_qdrant_repository"]
        
        # 确保 embedding_client 已初始化
        if not hasattr(embedding_client, 'client') or embedding_client.client is None:
            logger.warning("Embedding client not initialized, re-initializing...")
            embedding_client.init()
        
        logger.info(f"Embedding client ready: {type(embedding_client).__name__}")

        # 用 LLM 把用户问法扩展成“指标概念”列表，例如“销售总额”可扩展出“GMV”“成交额”
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_metric_recall"),
            input_variables=["query"],
        )
        # 指标扩展 prompt 要求只输出 JSON 数组，解析后 result 就是 list[str]
        output_parser = JsonOutputParser()
        # LCEL 管道：填充提示词 -> 调用模型 -> 解析 JSON
        chain = prompt | llm | output_parser

        result = await chain.ainvoke({"query": query})

        # 通用关键词和指标扩展词都参与召回，提升同义指标的命中率
        keywords = set(keywords + result)

        # 用指标 id 做唯一键，避免多个关键词命中同一个指标时重复写入 state
        metric_hits_map = {}
        metric_info_map: dict[str, MetricInfo] = {}
        for keyword in keywords:
            # 指标库是向量集合，查询词必须先 Embedding 成 query vector
            embedding = await embedding_client.embed_query(keyword)
            current_hits = await metric_qdrant_repository.search_with_scores(embedding)
            for hit in current_hits:
                annotated_hit = replace(
                    hit,
                    matched_keywords=[keyword],
                    match_count=1,
                    score_history=[hit.score],
                )
                if hit.entity_id not in metric_hits_map:
                    metric_hits_map[hit.entity_id] = annotated_hit
                else:
                    metric_hits_map[hit.entity_id] = merge_recall_hit(
                        metric_hits_map[hit.entity_id],
                        annotated_hit,
                    )
                metric_info_map[hit.entity_id] = MetricInfo(**metric_hits_map[hit.entity_id].payload)

        # 写回 state 的是业务实体列表和带得分的 hit 列表
        retrieved_metric_infos: list[MetricInfo] = list(metric_info_map.values())
        try:
            recalled_metric_hits = [asdict(hit) for hit in metric_hits_map.values()]
        except Exception as exc:
            logger.warning(f"degrade recalled_metric_hits because aggregation failed: {exc}")
            recalled_metric_hits = []
        logger.info(f"检索到指标信息：{list(metric_info_map.keys())}")
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "retrieved_metric_infos": retrieved_metric_infos,
            "recalled_metric_hits": recalled_metric_hits,
        }
    except Exception as e:
        import traceback
        import sys
        logger.error(f"{step} failed: {type(e).__name__}: {e}")
        logger.error(f"Full traceback:\n{traceback.format_exc()}")
        if 'httpx' in str(type(e)):
            logger.error(f"HTTPX error details: {sys.exc_info()}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
