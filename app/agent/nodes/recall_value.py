"""
字段取值召回节点

负责从字段值全文索引中召回候选取值
当用户问题里出现店铺名 类目名 地区名等业务值时，这一步可以帮助定位真实字段和值
实现路径和字段/指标召回不同：关键词扩展 -> Elasticsearch 全文检索 -> ValueInfo 去重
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
from app.entities.value_info import ValueInfo
from app.prompt.prompt_loader import load_prompt


async def recall_value(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    """召回和用户问题相关的字段取值"""

    writer = runtime.stream_writer
    step = "召回字段取值"
    writer({"type": "progress", "step": step, "status": "running"})

    try:
        # query 用于让 LLM 生成字段值层面的检索词，keywords 来自上游通用关键词抽取
        query = state["query"]
        keywords = state["keywords"]
        # 字段取值更关注真实文本命中，因此这里走 Elasticsearch，而不是向量检索
        value_es_repository = runtime.context["value_es_repository"]
        
        logger.info(f"Value ES repository ready: {type(value_es_repository).__name__}")

        # 用 LLM 把用户问法扩展成“可能出现在字段值里的词”
        # 例如“华北地区”可以补充出“华北”，避免 SQL 条件值和真实存储值不一致
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_value_recall"),
            input_variables=["query"],
        )
        # 字段值扩展 prompt 要求只输出 JSON 数组，解析后 result 就是 list[str]
        output_parser = JsonOutputParser()
        # LCEL 管道：填充提示词 -> 调用模型 -> 解析 JSON
        chain = prompt | llm | output_parser

        result = await chain.ainvoke({"query": query})

        # 通用关键词和字段值扩展词一起检索 ES，尽量提高真实取值召回率
        keywords = set(keywords + result)

        # 用 ValueInfo.id 去重，避免多个关键词命中同一条字段值记录
        value_hits_map = {}
        value_infos_map: dict[str, ValueInfo] = {}
        for keyword in keywords:
            current_hits = await value_es_repository.search_with_scores(keyword)
            for hit in current_hits:
                annotated_hit = replace(
                    hit,
                    matched_keywords=[keyword],
                    match_count=1,
                    score_history=[hit.score],
                )
                if hit.entity_id not in value_hits_map:
                    value_hits_map[hit.entity_id] = annotated_hit
                else:
                    value_hits_map[hit.entity_id] = merge_recall_hit(
                        value_hits_map[hit.entity_id],
                        annotated_hit,
                    )
                value_infos_map[hit.entity_id] = ValueInfo(**value_hits_map[hit.entity_id].payload)

        # 写回 state 的是去重后的字段值实体和带得分的 hit 列表
        retrieved_value_infos: list[ValueInfo] = list(value_infos_map.values())
        try:
            recalled_value_hits = [asdict(hit) for hit in value_hits_map.values()]
        except Exception as exc:
            logger.warning(f"degrade recalled_value_hits because aggregation failed: {exc}")
            recalled_value_hits = []
        logger.info(f"检索到字段取值：{list(value_infos_map.keys())}")
        writer({"type": "progress", "step": step, "status": "success"})
        return {
            "retrieved_value_infos": retrieved_value_infos,
            "recalled_value_hits": recalled_value_hits,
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
