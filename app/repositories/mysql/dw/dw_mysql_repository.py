"""
数仓 MySQL 仓储

这一层对应文档里的 DW Repository，职责是到真实数仓中补齐配置文件里
没有显式维护的信息，例如字段类型和字段示例值。Service 层只关心
“需要哪些信息”，具体怎样查数仓由仓储层统一封装
SQL 生成闭环中的数据库环境读取 SQL 校验和最终查询执行也集中放在这里
"""

import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class DWMySQLRepository:
    """负责查询数仓真实表结构和字段样例值，并在查询执行时提供超时保护"""

    def __init__(self, session: AsyncSession, query_timeout_seconds: float = 15.0):
        self.session = session
        self.query_timeout_seconds = max(1.0, float(query_timeout_seconds))

    async def _apply_execution_timeout(self) -> None:
        """在支持 MAX_EXECUTION_TIME 的 MySQL 会话上设置语句级超时（毫秒）"""
        timeout_ms = int(self.query_timeout_seconds * 1000)
        try:
            await self.session.execute(text(f"SET SESSION MAX_EXECUTION_TIME = {timeout_ms}"))
        except Exception:
            # 非 MySQL 方言或受限测试 mock 会话时忽略，依赖外层 asyncio.wait_for 兜底
            pass

    async def get_column_types(self, table_name: str) -> dict[str, str]:
        """查询整张表的字段类型，作为 ColumnInfo.type 的真实来源"""
        sql = f"show columns from {table_name}"
        result = await self.session.execute(text(sql))
        result_dict = result.mappings().fetchall()
        return {row["Field"]: row["Type"] for row in result_dict}

    async def get_column_values(
        self, table_name: str, column_name: str, limit: int = 10
    ) -> list:
        """抽样查询字段示例值，供元数据入库和后续检索链路复用"""
        sql = f"select distinct {column_name} from {table_name} limit {limit}"
        result = await self.session.execute(text(sql))
        return [row[0] for row in result.fetchall()]

    async def get_db_info(self):
        """读取当前数仓数据库的方言和版本，供 SQL 生成提示词使用"""
        sql = "select version()"
        result = await self.session.execute(text(sql))
        version = result.scalar()

        dialect = self.session.bind.dialect.name
        return {"dialect": dialect, "version": version}

    async def validate(self, sql: str):
        """用 EXPLAIN 让数据库提前解析 SQL，发现语法 表名 字段名等错误"""
        explain_sql = f"explain {sql}"
        await asyncio.wait_for(
            self.session.execute(text(explain_sql)),
            timeout=self.query_timeout_seconds,
        )

    async def run(self, sql: str) -> list[dict]:
        """执行最终 SQL，附加超时保护并把行对象转换成前端更易消费的字典列表"""
        await self._apply_execution_timeout()
        try:
            result = await asyncio.wait_for(
                self.session.execute(text(sql)),
                timeout=self.query_timeout_seconds,
            )
            return [dict(row) for row in result.mappings().fetchall()]
        except TimeoutError as exc:
            raise TimeoutError(
                f"SQL execution exceeded timeout of {self.query_timeout_seconds:.1f}s"
            ) from exc
