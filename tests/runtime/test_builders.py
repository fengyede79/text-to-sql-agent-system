import importlib
import sys


def test_builders_module_import_is_lightweight():
    sys.modules.pop("app.runtime.builders", None)
    sys.modules.pop("app.runtime", None)
    sys.modules.pop("app.runtime.query_runtime", None)
    sys.modules.pop("app.repositories.es.value_es_repository", None)

    importlib.import_module("app.runtime.builders")

    assert "app.repositories.es.value_es_repository" not in sys.modules
    assert "app.runtime.query_runtime" not in sys.modules


def test_runtime_package_exports_query_runtime_symbols_lazily():
    sys.modules.pop("app.runtime", None)
    sys.modules.pop("app.runtime.query_runtime", None)

    runtime_package = importlib.import_module("app.runtime")

    assert "app.runtime.query_runtime" not in sys.modules
    assert runtime_package.QueryRuntime.__name__ == "QueryRuntime"
    assert runtime_package.QueryInputState.__name__ == "QueryInputState"
    assert "app.runtime.query_runtime" in sys.modules


def test_build_query_runtime_returns_runtime_with_same_dependencies():
    from app.runtime.builders import build_query_runtime
    from app.runtime.query_runtime import QueryRuntime

    meta_repository = object()
    embedding_client = object()
    dw_repository = object()
    column_repository = object()
    metric_repository = object()
    value_repository = object()

    runtime = build_query_runtime(
        meta_mysql_repository=meta_repository,
        embedding_client=embedding_client,
        dw_mysql_repository=dw_repository,
        column_qdrant_repository=column_repository,
        metric_qdrant_repository=metric_repository,
        value_es_repository=value_repository,
    )

    assert isinstance(runtime, QueryRuntime)
    assert runtime.meta_mysql_repository is meta_repository
    assert runtime.embedding_client is embedding_client
    assert runtime.dw_mysql_repository is dw_repository
    assert runtime.column_qdrant_repository is column_repository
    assert runtime.metric_qdrant_repository is metric_repository
    assert runtime.value_es_repository is value_repository


def test_build_query_service_wraps_runtime():
    from app.runtime.builders import build_query_service
    from app.services.query_service import QueryService

    runtime = object()

    service = build_query_service(runtime)

    assert isinstance(service, QueryService)
    assert service.runtime is runtime
