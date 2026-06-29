"""
Embedding + Qdrant 多关键词检索集成冒烟测试

属于冒烟测试层（第④层），验证 Embedding 向量化 + Qdrant 向量检索的多关键词流程在真实服务上能否正常工作。
不是主要回归机制，仅作为端到端基础设施健康检查。

前置条件：
  - Docker 服务运行（Qdrant、Embedding 服务）
  - 已运行 build_meta_knowledge.py 构建元数据索引
  - 无需 LLM API Key

运行方式：uv run python -m tests.integration.test_embedding_retrieval
"""

import asyncio
from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository


async def test():
    embedding_client_manager.init()
    qdrant_client_manager.init()
    try:
        repo = ColumnQdrantRepository(qdrant_client_manager.client)

        keywords = ["销售额", "大区", "统计"]
        print(f"测试关键词: {keywords}")

        column_info_map = {}
        for i, keyword in enumerate(keywords):
            print(f"\n[{i+1}/{len(keywords)}] 处理关键词: '{keyword}'")

            embedding = await embedding_client_manager.embed_query(keyword)
            print(f"  向量维度: {len(embedding)}")

            results = await repo.search(embedding)
            print(f"  检索到 {len(results)} 个字段")

            for column_info in results:
                if column_info.id not in column_info_map:
                    column_info_map[column_info.id] = column_info

        print(f"\n去重后共 {len(column_info_map)} 个唯一字段:")
        for cid in list(column_info_map.keys())[:10]:
            print(f"  - {cid}")

    except Exception as e:
        print(f"集成测试失败: {type(e).__name__}: {e}")
        raise
    finally:
        await embedding_client_manager.close()
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
