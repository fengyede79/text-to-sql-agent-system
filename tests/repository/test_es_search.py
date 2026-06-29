"""
ES 仓储层冒烟测试

属于冒烟测试层（第④层），验证 ValueESRepository 的全文检索功能在真实服务上能否正常工作。
不是主要回归机制，仅作为基础设施健康检查。

前置条件：
  - Docker 服务运行（Elasticsearch）
  - 已运行 build_meta_knowledge.py 构建元数据索引
  - 无需 Embedding 服务
  - 无需 LLM API Key

运行方式：uv run python -m tests.repository.test_es_search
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
        raise
    finally:
        await es_client_manager.close()


if __name__ == "__main__":
    asyncio.run(test())
