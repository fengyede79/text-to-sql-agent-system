"""
问数接口请求体定义

集中声明 API 层输入输出的数据结构，让路由函数只处理业务流程，
字段校验和 OpenAPI 文档生成交给 Pydantic 与 FastAPI 完成。
"""

from pydantic import BaseModel, Field


class QuerySchema(BaseModel):
    """`/api/query` 请求体，承载用户输入的自然语言问题及可选会话与权限上下文"""

    # 前端请求体中的 query 字段，例如 {"query": "统计华北地区销售额"}
    query: str
    # 可选会话 ID，用于多轮上下文追问与澄清闭环
    session_id: str | None = None
    # 可选用户身份与角色列表（RBAC 开启时生效）
    user_id: str | None = None
    roles: list[str] = Field(default_factory=list)
