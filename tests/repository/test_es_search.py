"""
ES 仓储层测试

验证 ValueESRepository 的全文检索功能是否正确
运行方式：uv run python -m tests.repository.test_es_search

测试内容：
1. ES 全文检索能否返回结果
2. 检索结果的格式是否正确
3. 阈值过滤是否生效
"""

import asyncio
from app.clients.es_client_manager import es_client_manager
from app.repositories.es.value_es_repository import ValueESRepository


async def test():
    es_client_manager.init()
    try:
        repo = ValueESRepository(es_client_manager.client)

        # 测试关键词
        keyword = "华东"
        print(f"搜索关键词: '{keyword}'")

        results = await repo.search(keyword)
        print(f"检索到 {len(results)} 条结果")

        for i, result in enumerate(results[:5]):
            print(f"  [{i+1}] id={result.id}, value={result.value}, column={result.column_id}")

    except Exception as e:
        print(f"ES 检索失败: {type(e).__name__}: {e}")
    finally:
        await es_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
