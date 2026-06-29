"""
Embedding + Qdrant 集成测试

验证 Embedding 向量化 + Qdrant 向量检索 的多关键词检索流程
运行方式：uv run python -m tests.integration.test_embedding_retrieval

测试内容：
1. 多个关键词能否依次向量化和检索
2. 去重逻辑是否正确
3. 最终返回的字段列表是否完整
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
    finally:
        await embedding_client_manager.close()
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
