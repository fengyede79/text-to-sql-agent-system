"""
字段召回节点

负责根据关键词与 SemanticPlan 维度/过滤槽位从字段向量知识库中召回候选字段。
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
from app.entities.column_info import ColumnInfo
from app.prompt.prompt_loader import load_prompt


async def recall_column(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回和用户问题语义相关的字段元数据"""

    writer = runtime.stream_writer
    step = "召回字段信息"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        keywords = list(state["keywords"])
        query = state["query"]
        slot_signals = state.get("semantic_slot_signals") or {}
        slot_dimensions = list(slot_signals.get("dimension_queries") or [])
        slot_filters = list(slot_signals.get("filter_values") or [])
        slot_time = list(slot_signals.get("time_hints") or [])

        column_qdrant_repository = runtime.context["column_qdrant_repository"]
        embedding_client = runtime.context["embedding_client"]

        if not hasattr(embedding_client, "client") or embedding_client.client is None:
            logger.warning("Embedding client not initialized, re-initializing...")
            embedding_client.init()

        logger.info(f"Embedding client ready: {type(embedding_client).__name__}")

        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_column_recall"),
            input_variables=["query"],
        )
        output_parser = JsonOutputParser()
        chain = prompt | llm | output_parser

        result = await chain.ainvoke({"query": query})

        ordered_terms: list[str] = []
        seen_terms: set[str] = set()
        for term in slot_dimensions + slot_filters + slot_time + list(result or []) + keywords:
            cleaned = str(term).strip()
            if cleaned and cleaned not in seen_terms:
                seen_terms.add(cleaned)
                ordered_terms.append(cleaned)

        column_hits_map = {}
        column_info_map: dict[str, ColumnInfo] = {}
        for keyword in ordered_terms:
            embedding = await embedding_client.embed_query(keyword)
            current_hits = await column_qdrant_repository.search_with_scores(embedding)
            for hit in current_hits:
                annotated_hit = replace(
                    hit,
                    matched_keywords=[keyword],
                    match_count=1,
                    score_history=[hit.score],
                )
                if hit.entity_id not in column_hits_map:
                    column_hits_map[hit.entity_id] = annotated_hit
                else:
                    column_hits_map[hit.entity_id] = merge_recall_hit(
                        column_hits_map[hit.entity_id],
                        annotated_hit,
                    )
                column_info_map[hit.entity_id] = ColumnInfo(**column_hits_map[hit.entity_id].payload)

        retrieved_column_infos: list[ColumnInfo] = list(column_info_map.values())
        try:
            recalled_column_hits = [asdict(hit) for hit in column_hits_map.values()]
        except Exception as exc:
            logger.warning(f"degrade recalled_column_hits because aggregation failed: {exc}")
            recalled_column_hits = []

        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "retrieved_column_infos": retrieved_column_infos,
            "recalled_column_hits": recalled_column_hits,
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
