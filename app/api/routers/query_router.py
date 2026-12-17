"""
问数查询与会话管理接口路由

负责定义前端访问的 `/api/query`、`/api/sessions` 和 `/api/observability/metrics` 接口。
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
from app.observability.metrics import metrics_collector
from app.runtime.builders import get_shared_session_store
from app.runtime.session_store import serialize_turn
from app.security.rbac import UserContext
from app.services.query_service import QueryService

query_router = APIRouter()


@query_router.post("/api/query")
async def query_handler(
    query: QuerySchema,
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

    service_kwargs = {}
    if query.session_id:
        service_kwargs["session_id"] = query.session_id
    if query.user_id or query.roles:
        service_kwargs["user_context"] = UserContext(
            user_id=query.user_id or "anonymous",
            roles=tuple(query.roles) if query.roles else ("analyst",),
        )

    try:
        async def stream_with_observability():
            try:
                async for message in query_service.query(query.query, **service_kwargs):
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


@query_router.get("/api/sessions")
async def list_sessions():
    """列出最近的多轮问数会话"""
    store = get_shared_session_store()
    if store is None:
        return {"sessions": []}
    return {"sessions": store.list_sessions()}


@query_router.get("/api/sessions/{session_id}")
async def get_session_history(session_id: str):
    """获取指定会话的历史轮次"""
    store = get_shared_session_store()
    if store is None:
        return {"session_id": session_id, "turns": []}
    turns = store.get_history(session_id, limit=50)
    return {
        "session_id": session_id,
        "turns": [serialize_turn(turn) for turn in turns],
    }


@query_router.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    """删除指定会话历史"""
    store = get_shared_session_store()
    if store is not None:
        store.delete_session(session_id)
    return {"status": "deleted", "session_id": session_id}


@query_router.get("/api/observability/metrics")
async def get_observability_metrics():
    """返回运行时请求计数、缓存命中率与 P50/P95 延迟快照"""
    return metrics_collector.snapshot()
