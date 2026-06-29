"""
Embedding 服务可达性冒烟测试

属于冒烟测试层（第④层），仅检查 Embedding 服务是否正常运行、能否连通。
不是主要回归机制，不验证业务逻辑。

前置条件：
  - Docker 服务运行（Embedding 服务）
  - 无需元数据索引
  - 无需 LLM API Key

运行方式：uv run python -m tests.connectivity.test_embedding_service
"""

import asyncio
from app.clients.embedding_client_manager import embedding_client_manager


async def test():
    embedding_client_manager.init()
    try:
        emb = await embedding_client_manager.embed_query("test")
        print(f"Embedding 服务连通，向量维度: {len(emb)}")
    except Exception as e:
        print(f"Embedding 服务连接失败: {type(e).__name__}: {e}")
        raise
    finally:
        await embedding_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
