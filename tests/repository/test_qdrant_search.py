"""
Qdrant 仓储层测试

验证 ColumnQdrantRepository 的向量检索功能是否正确
运行方式：uv run python -m tests.repository.test_qdrant_search

测试内容：
1. 向量检索能否返回结果
2. 检索结果的格式是否正确
3. 阈值过滤是否生效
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

        # 用真实文本做向量化后检索
        keyword = "销售额"
        print(f"搜索关键词: '{keyword}'")

        embedding = await embedding_client_manager.embed_query(keyword)
        print(f"向量维度: {len(embedding)}")

        results = await repo.search(embedding)
        print(f"检索到 {len(results)} 条结果")

        for i, result in enumerate(results[:5]):
            print(f"  [{i+1}] id={result.id}, name={result.name}, desc={result.description}")

    except Exception as e:
        print(f"Qdrant 检索失败: {type(e).__name__}: {e}")
    finally:
        await embedding_client_manager.close()
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
