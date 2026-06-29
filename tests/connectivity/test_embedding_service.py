"""
Embedding 服务连通性测试

验证 Docker 中的 text-embeddings-inference 服务是否正常运行、能否连通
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
    finally:
        await embedding_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
