"""
应用主配置

定义 conf/app_config.yaml 在程序中的结构化配置对象
项目启动后会在这里一次性完成配置文件加载和类型化转换，其他模块只需要导入 app_config
就可以按属性方式读取日志 MySQL Qdrant Embedding Elasticsearch 和 LLM 配置
"""

from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from omegaconf import OmegaConf


@dataclass
class File:
    """文件日志配置"""

    enable: bool
    level: str
    path: str
    rotation: str
    retention: str


@dataclass
class Console:
    """控制台日志配置"""

    enable: bool
    level: str


@dataclass
class LoggingConfig:
    """日志总配置"""

    file: File
    console: Console


@dataclass
class DBConfig:
    """MySQL 连接配置"""

    host: str
    port: int
    user: str
    password: str
    database: str
    query_timeout_seconds: float = 15.0


@dataclass
class QdrantConfig:
    """Qdrant 连接与向量维度配置"""

    host: str
    port: int
    embedding_size: int


@dataclass
class EmbeddingConfig:
    """Embedding 服务配置"""

    host: str
    port: int
    model: str


@dataclass
class ESConfig:
    """Elasticsearch 配置"""

    host: str
    port: int
    index_name: str


@dataclass
class LLMConfig:
    """大模型调用配置"""

    model_name: str
    api_key: str
    base_url: str
    fallback_models: list = field(default_factory=list)  # 备选模型列表，额度耗尽时自动切换


@dataclass
class PreflightConfig:
    """Preflight semantic routing configuration."""

    enable_semantic: bool
    local_model_name: str
    local_base_url: str
    fallback_model_name: str
    confidence_threshold: float


@dataclass
class SQLSafetyConfig:
    """AST-backed SQL safety policy configuration."""

    enabled: bool
    default_limit: int
    max_limit: int
    reject_comments: bool
    reject_select_star: bool


@dataclass
class RecoveryConfig:
    """Controlled recovery agent configuration."""

    enabled: bool
    local_observer_enabled: bool
    large_fallback_enabled: bool
    local_model_name: str
    local_base_url: str
    fallback_model_name: str
    confidence_threshold: float
    max_attempts: int
    max_retrieval_attempts: int
    max_sql_regeneration_attempts: int
    trigger_empty_result: bool
    trigger_unfriendly_columns: bool


@dataclass
class SemanticPlanShadowConfig:
    """Semantic Plan shadow observer configuration."""

    enabled: bool
    run_name: str
    output_dir: str
    mode: str
    timeout_ms: int


@dataclass
class SemanticPlanRuntimeConfig:
    """Semantic Plan mainchain dual-mode configuration."""

    mode: str = "legacy"
    confidence_threshold: float = 0.7
    max_keywords: int = 12
    fallback_to_legacy: bool = True
    provider_mode: str = "disabled"
    base_model_path: str | None = None
    adapter_path: str | None = None
    max_new_tokens: int = 256
    device: str = "auto"
    remote_url: str | None = None
    remote_timeout_seconds: float = 20


@dataclass
class SessionConfig:
    """Multi-turn session persistence configuration."""

    enabled: bool = True
    backend: str = "memory"
    sqlite_path: str = "logs/sessions.db"
    max_history_turns: int = 6


@dataclass
class CacheConfig:
    """Query result cache configuration."""

    enabled: bool = True
    ttl_seconds: int = 300
    max_entries: int = 256
    similarity_threshold: float = 0.92


@dataclass
class RBACConfig:
    """Role-based access control & row-level security configuration."""

    enabled: bool = False
    default_role: str = "analyst"


@dataclass
class AppConfig:
    """项目级总配置入口"""

    logging: LoggingConfig
    db_meta: DBConfig
    db_dw: DBConfig
    qdrant: QdrantConfig
    embedding: EmbeddingConfig
    es: ESConfig
    llm: LLMConfig
    preflight: PreflightConfig
    recovery: RecoveryConfig
    sql_safety: SQLSafetyConfig
    semantic_plan_shadow: SemanticPlanShadowConfig
    semantic_plan_runtime: SemanticPlanRuntimeConfig
    session: SessionConfig = field(default_factory=SessionConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    rbac: RBACConfig = field(default_factory=RBACConfig)


# 从当前文件位置回到项目根目录，再定位到 conf/app_config.yaml
project_root = Path(__file__).parents[2]
config_file = project_root / "conf" / "app_config.yaml"

# 先读取本地 .env，让 YAML 中的 ${oc.env:...} 可以解析到敏感配置
load_dotenv(project_root / ".env")

# 读取 YAML 配置内容
context = OmegaConf.load(config_file)

# 根据 AppConfig 生成结构化配置 schema
schema = OmegaConf.structured(AppConfig)

# 把配置结构和配置值合并，再转换成可以直接按属性访问的对象
app_config: AppConfig = OmegaConf.to_object(OmegaConf.merge(schema, context))

if __name__ == "__main__":
    print(app_config.es.host)
