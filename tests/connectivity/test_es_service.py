"""
Elasticsearch 服务可达性冒烟测试

属于冒烟测试层（第④层），仅检查 ES 服务是否正常运行、索引能否创建。
不是主要回归机制，不验证业务逻辑。

前置条件：
  - Docker 服务运行（Elasticsearch）
  - 无需元数据索引
  - 无需 Embedding 服务
  - 无需 LLM API Key

运行方式：uv run python -m tests.connectivity.test_es_service
"""

import asyncio
from elasticsearch import AsyncElasticsearch


async def test():
    client = AsyncElasticsearch("http://localhost:9200")
    try:
        # 测试连通
        ping_result = await client.ping()
        print(f"ES 服务连通: {ping_result}")

        # 测试索引创建
        test_index = "test_connectivity_index"
        if not await client.indices.exists(index=test_index):
            await client.indices.create(
                index=test_index,
                mappings={
                    "dynamic": False,
                    "properties": {
                        "id": {"type": "keyword"},
                        "value": {"type": "text"},
                    },
                },
            )
            print(f"测试索引 '{test_index}' 创建成功")
            # 清理测试索引
            await client.indices.delete(index=test_index)
            print(f"测试索引 '{test_index}' 已清理")
        else:
            print(f"测试索引 '{test_index}' 已存在")
    except Exception as e:
        print(f"ES 连接失败: {type(e).__name__}: {e}")
        raise
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(test())
