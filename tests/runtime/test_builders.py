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


def test_build_query_runtime_attaches_disabled_shadow_observer():
    from app.runtime.builders import build_query_runtime

    runtime = build_query_runtime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
    )

    assert runtime.shadow_observer is not None
    assert type(runtime.shadow_observer).__name__ == "DisabledShadowRuntimeObserver"


def test_build_query_runtime_uses_semantic_plan_shadow_config(monkeypatch, tmp_path):
    from app.conf import app_config as app_config_module
    from app.conf.app_config import SemanticPlanShadowConfig
    from app.runtime.builders import build_query_runtime

    monkeypatch.setattr(
        app_config_module.app_config,
        "semantic_plan_shadow",
        SemanticPlanShadowConfig(
            enabled=True,
            run_name="test",
            output_dir=str(tmp_path),
            mode="fixture",
            timeout_ms=3000,
        ),
    )

    runtime = build_query_runtime(
        meta_mysql_repository=object(),
        embedding_client=object(),
        dw_mysql_repository=object(),
        column_qdrant_repository=object(),
        metric_qdrant_repository=object(),
        value_es_repository=object(),
    )

    assert type(runtime.shadow_observer).__name__ == "FileShadowRuntimeObserver"


def test_build_semantic_plan_shadow_observer_disabled_by_default():
    from app.conf.app_config import SemanticPlanShadowConfig
    from app.runtime.builders import build_semantic_plan_shadow_observer

    config = SemanticPlanShadowConfig(
        enabled=False, run_name="test", output_dir="/tmp/test", mode="disabled", timeout_ms=3000
    )
    observer = build_semantic_plan_shadow_observer(config)
    assert type(observer).__name__ == "DisabledShadowRuntimeObserver"


def test_build_semantic_plan_shadow_observer_enabled_fixture_mode():
    from app.conf.app_config import SemanticPlanShadowConfig
    from app.runtime.builders import build_semantic_plan_shadow_observer

    config = SemanticPlanShadowConfig(
        enabled=True, run_name="test", output_dir="/tmp/test", mode="fixture", timeout_ms=3000
    )
    observer = build_semantic_plan_shadow_observer(config)
    assert type(observer).__name__ == "FileShadowRuntimeObserver"


def test_build_semantic_plan_shadow_observer_enabled_disabled_mode():
    from app.conf.app_config import SemanticPlanShadowConfig
    from app.runtime.builders import build_semantic_plan_shadow_observer

    config = SemanticPlanShadowConfig(
        enabled=True, run_name="test", output_dir="/tmp/test", mode="disabled", timeout_ms=3000
    )
    observer = build_semantic_plan_shadow_observer(config)
    assert type(observer).__name__ == "DisabledShadowRuntimeObserver"


def test_build_semantic_plan_shadow_observer_model_mode_returns_disabled():
    from app.conf.app_config import SemanticPlanShadowConfig
    from app.runtime.builders import build_semantic_plan_shadow_observer

    config = SemanticPlanShadowConfig(
        enabled=True, run_name="test", output_dir="/tmp/test", mode="model", timeout_ms=3000
    )
    observer = build_semantic_plan_shadow_observer(config)
    assert type(observer).__name__ == "DisabledShadowRuntimeObserver"
