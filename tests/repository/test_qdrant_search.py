"""
Qdrant 仓储层冒烟测试

属于冒烟测试层（第④层），验证 ColumnQdrantRepository 的向量检索功能在真实服务上能否正常工作。
不是主要回归机制，仅作为基础设施健康检查。

前置条件：
  - Docker 服务运行（Qdrant、Embedding 服务）
  - 已运行 build_meta_knowledge.py 构建元数据索引
  - 无需 LLM API Key

运行方式：uv run python -m tests.repository.test_qdrant_search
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
        raise
    finally:
        await embedding_client_manager.close()
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
