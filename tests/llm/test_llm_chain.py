"""
LLM 调用链测试

验证 Prompt 加载 → LLM 调用 → JSON 解析 这条链路是否正常
运行方式：uv run python -m tests.llm.test_llm_chain

测试场景：
1. 字段召回的关键词扩展（extend_keywords_for_column_recall）
2. 取值召回的关键词扩展（extend_keywords_for_value_recall）
3. 指标召回的关键词扩展（extend_keywords_for_metric_recall）
"""

import asyncio
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from app.agent.llm import llm
from app.prompt.prompt_loader import load_prompt


async def test_column_recall_keywords():
    """测试字段召回的关键词扩展"""
    query = "统计2025年第一季度各大区的销售额"
    prompt = PromptTemplate(
        template=load_prompt("extend_keywords_for_column_recall"),
        input_variables=["query"],
    )
    chain = prompt | llm | JsonOutputParser()
    result = await chain.ainvoke({"query": query})
    print(f"字段召回关键词: {result}")
    return result


async def test_value_recall_keywords():
    """测试取值召回的关键词扩展"""
    query = "统计2025年第一季度各大区的销售额"
    prompt = PromptTemplate(
        template=load_prompt("extend_keywords_for_value_recall"),
        input_variables=["query"],
    )
    chain = prompt | llm | JsonOutputParser()
    result = await chain.ainvoke({"query": query})
    print(f"取值召回关键词: {result}")
    return result


async def test_metric_recall_keywords():
    """测试指标召回的关键词扩展"""
    query = "统计2025年第一季度各大区的销售额"
    prompt = PromptTemplate(
        template=load_prompt("extend_keywords_for_metric_recall"),
        input_variables=["query"],
    )
    chain = prompt | llm | JsonOutputParser()
    result = await chain.ainvoke({"query": query})
    print(f"指标召回关键词: {result}")
    return result


async def main():
    print("=" * 50)
    print("测试 LLM 调用链")
    print("=" * 50)

    print("\n[1/3] 字段召回关键词扩展:")
    await test_column_recall_keywords()

    print("\n[2/3] 取值召回关键词扩展:")
    await test_value_recall_keywords()

    print("\n[3/3] 指标召回关键词扩展:")
    await test_metric_recall_keywords()

    print("\n" + "=" * 50)
    print("LLM 调用链测试完成")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
