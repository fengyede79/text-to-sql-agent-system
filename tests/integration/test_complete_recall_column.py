"""
完整字段召回流程集成冒烟测试

属于冒烟测试层（第④层），完整模拟 recall_column 节点的执行流程：
LLM 关键词扩展 → Embedding 向量化 → Qdrant 向量检索 → 结果去重。
不是主要回归机制，仅作为最全面的端到端基础设施健康检查。

前置条件：
  - Docker 服务运行（Qdrant、Embedding 服务）
  - 已运行 build_meta_knowledge.py 构建元数据索引
  - LLM API Key 已配置（需要调用百炼 API 扩展关键词）

运行方式：uv run python -m tests.integration.test_complete_recall_column
"""

import asyncio
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from app.agent.llm import llm
from app.prompt.prompt_loader import load_prompt
from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository


async def test():
    embedding_client_manager.init()
    qdrant_client_manager.init()
    try:
        repo = ColumnQdrantRepository(qdrant_client_manager.client)

        query = "统计2025年第一季度各大区的销售额"
        initial_keywords = ["第一季度", "大区", "统计", "销售额"]

        print(f"用户问题: {query}")
        print(f"初始关键词: {initial_keywords}")

        # Step 1: LLM 扩展关键词
        print("\n[Step 1] LLM 关键词扩展...")
        prompt = PromptTemplate(
            template=load_prompt("extend_keywords_for_column_recall"),
            input_variables=["query"],
        )
        chain = prompt | llm | JsonOutputParser()
        extended_keywords = await chain.ainvoke({"query": query})
        print(f"扩展关键词: {extended_keywords}")

        all_keywords = set(initial_keywords + extended_keywords)
        print(f"合并后共 {len(all_keywords)} 个关键词")

        # Step 2: Embedding + Qdrant 检索
        print(f"\n[Step 2] 向量化和检索...")
        column_info_map = {}

        for i, keyword in enumerate(all_keywords):
            print(f"  [{i+1}/{len(all_keywords)}] '{keyword}'")

            embedding = await embedding_client_manager.embed_query(keyword)
            results = await repo.search(embedding)

            for column_info in results:
                if column_info.id not in column_info_map:
                    column_info_map[column_info.id] = column_info

        print(f"\n最终召回 {len(column_info_map)} 个唯一字段:")
        for cid in list(column_info_map.keys()):
            col = column_info_map[cid]
            print(f"  - {cid}: {col.description}")

    except Exception as e:
        print(f"集成测试失败: {type(e).__name__}: {e}")
        raise
    finally:
        await embedding_client_manager.close()
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
