"""
问数查询接口路由

负责定义前端访问的 `/api/query` 接口，把 HTTP 请求交给 QueryService，
并把问数智能体执行过程以 SSE 形式持续返回给客户端。
路由层只处理请求体、依赖声明和响应类型，不直接创建 Repository 或执行图节点。
"""

from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends
from starlette.responses import StreamingResponse

from app.api.dependencies import get_query_service
from app.api.schemas.query_schema import QuerySchema
from app.core.log import logger
from app.observability import build_query_lifecycle_record
from app.services.query_service import QueryService

# 当前模块只维护查询相关接口，避免后续所有 API 都挤在 main.py 中
query_router = APIRouter()


@query_router.post("/api/query")
async def query_handler(
    # 请求体参数：FastAPI 会把前端 JSON 自动解析成 QuerySchema
    query: QuerySchema,
    # 服务依赖：FastAPI 会调用 get_query_service，递归组装它所需的仓储和客户端
    query_service: Annotated[QueryService, Depends(get_query_service)],
):
    """接收用户自然语言问题，并流式返回 LangGraph 工作流输出"""

    started = perf_counter()
    logger.bind(
        **build_query_lifecycle_record(
            layer="route",
            action="query_request_received",
            query_text=query.query,
            status="started",
        )
    ).info("query request received")

    try:
        async def stream_with_observability():
            try:
                async for message in query_service.query(query.query):
                    yield message
            except Exception as exc:
                elapsed_ms = (perf_counter() - started) * 1000
                logger.bind(
                    **build_query_lifecycle_record(
                        layer="route",
                        action="query_request_failed",
                        query_text=query.query,
                        status="error",
                        elapsed_ms=elapsed_ms,
                        error_message=str(exc),
                    )
                ).error("query request failed")
                raise
            else:
                elapsed_ms = (perf_counter() - started) * 1000
                logger.bind(
                    **build_query_lifecycle_record(
                        layer="route",
                        action="query_request_finished",
                        query_text=query.query,
                        status="ok",
                        elapsed_ms=elapsed_ms,
                    )
                ).info("query request finished")

        logger.bind(
            **build_query_lifecycle_record(
                layer="route",
                action="query_stream_started",
                query_text=query.query,
                status="ok",
            )
        ).info("query stream started")

        return StreamingResponse(stream_with_observability(), media_type="text/event-stream")
    except Exception as exc:
        elapsed_ms = (perf_counter() - started) * 1000
        logger.bind(
            **build_query_lifecycle_record(
                layer="route",
                action="query_request_failed",
                query_text=query.query,
                status="error",
                elapsed_ms=elapsed_ms,
                error_message=str(exc),
            )
        ).error("query request failed")
        raise
