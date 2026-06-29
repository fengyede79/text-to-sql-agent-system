"""
Qdrant 连通性测试

验证 Docker 中的 Qdrant 服务是否正常运行、集合能否访问
运行方式：uv run python -m tests.connectivity.test_qdrant_service
"""

import asyncio
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository


async def test():
    qdrant_client_manager.init()
    try:
        repo = ColumnQdrantRepository(qdrant_client_manager.client)
        # 用随机向量测试检索功能
        result = await repo.search([0.1] * 1024)
        print(f"Qdrant 服务连通，字段集合中有 {len(result)} 条结果")
    except Exception as e:
        print(f"Qdrant 连接失败: {type(e).__name__}: {e}")
    finally:
        await qdrant_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
