"""
指标召回节点

负责根据用户问题从指标向量知识库中召回候选指标。
优先利用 SemanticPlan 解析出的结构化 metric_queries 直连 Qdrant 指标库。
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
        query = state["query"]
        keywords = list(state["keywords"])
        slot_signals = state.get("semantic_slot_signals") or {}
        slot_metrics = list(slot_signals.get("metric_queries") or [])
        embedding_client = runtime.context["embedding_client"]
        metric_qdrant_repository = runtime.context["metric_qdrant_repository"]

        if not hasattr(embedding_client, "client") or embedding_client.client is None:
            logger.warning("Embedding client not initialized, re-initializing...")
            embedding_client.init()

        logger.info(f"Embedding client ready: {type(embedding_client).__name__}")

        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_metric_recall"),
            input_variables=["query"],
        )
        output_parser = JsonOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke({"query": query})

        ordered_terms: list[str] = []
        seen_terms: set[str] = set()
        for term in slot_metrics + list(result or []) + keywords:
            cleaned = str(term).strip()
            if cleaned and cleaned not in seen_terms:
                seen_terms.add(cleaned)
                ordered_terms.append(cleaned)

        metric_hits_map = {}
        metric_info_map: dict[str, MetricInfo] = {}
        for keyword in ordered_terms:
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
        import sys
        import traceback

        logger.error(f"{step} failed: {type(e).__name__}: {e}")
        logger.error(f"Full traceback:\n{traceback.format_exc()}")
        if "httpx" in str(type(e)):
            logger.error(f"HTTPX error details: {sys.exc_info()}")
        writer({"type": "progress", "step": step, "status": "error"})
        raise
