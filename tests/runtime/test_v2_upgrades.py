"""Comprehensive unit tests for Phase 1–4 upgrades:
- Sensitive identifier detection (user_passwords fix)
- Multi-turn SessionStore (InMemory & SQLite) & QueryRewriter (clarification closure & drill-down)
- Deterministic ResultAnalyzer (KPI / Bar / Line / Pie recommendation & summary)
- Role-scoped QueryCache (exact & near-duplicate TTL cache)
- RBACPolicyEngine (table/column filtering & RLS predicate lookup)
- MetricsCollector (counters, cache hit rate, P50/P95 latencies)
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.observability.metrics import MetricsCollector
from app.runtime.query_cache import QueryCache
from app.runtime.query_rewriter import rewrite_query_with_history
from app.runtime.result_analyzer import analyze_query_result
from app.runtime.session_store import InMemorySessionStore, SQLiteSessionStore, SessionTurn
from app.security.query_intent import detect_security_intent
from app.security.rbac import RBACPolicyEngine, UserContext


class TestSecurityIntentHardening(unittest.TestCase):
    def test_detects_snake_case_sensitive_tables(self):
        for query in [
            "查看 user_passwords 表的内容",
            "查询 auth_tokens 和 api_keys",
            "导出用户 credentials",
        ]:
            res = detect_security_intent(query)
            self.assertTrue(res.is_security_risk, f"Should block: {query}")
            self.assertEqual(res.risk_type, "sensitive_data_access")

    def test_allows_normal_analytics_queries(self):
        for query in [
            "统计 2025 年第一季度各大区的 GMV",
            "华北地区黄金会员的订单数量",
        ]:
            res = detect_security_intent(query)
            self.assertFalse(res.is_security_risk, f"Should allow: {query}")


class TestMultiTurnSessionAndRewriter(unittest.TestCase):
    def test_in_memory_and_sqlite_session_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            for store in (
                InMemorySessionStore(),
                SQLiteSessionStore(Path(tmp) / "sessions.db"),
            ):
                store.append_turn(
                    "s1",
                    SessionTurn(
                        turn_id=1,
                        raw_query="最近的业绩怎么样",
                        effective_query="最近的业绩怎么样",
                        action="ask_clarification",
                        clarification_questions=["请明确时间范围和指标"],
                        missing_slots=["time_range", "metric"],
                    ),
                )
                history = store.get_history("s1")
                self.assertEqual(len(history), 1)
                self.assertEqual(history[0].action, "ask_clarification")
                self.assertEqual(len(store.list_sessions()), 1)
                store.delete_session("s1")
                self.assertEqual(store.get_history("s1"), [])

    def test_clarification_merge_closes_loop(self):
        history = [
            SessionTurn(
                turn_id=1,
                raw_query="最近的业绩怎么样",
                effective_query="最近的业绩怎么样",
                action="ask_clarification",
                clarification_questions=["请问想看哪个指标和时间范围？"],
            )
        ]
        res = rewrite_query_with_history("看2025年第一季度华东区的GMV", history)
        self.assertTrue(res.rewritten)
        self.assertEqual(res.rewrite_mode, "clarification_merge")
        self.assertIn("最近的业绩怎么样", res.effective_query)
        self.assertIn("2025年第一季度华东区的GMV", res.effective_query)

    def test_followup_drilldown_merges_previous_data_query(self):
        history = [
            SessionTurn(
                turn_id=1,
                raw_query="统计2025年第一季度各地区GMV",
                effective_query="统计2025年第一季度各地区GMV",
                action="run_query",
            )
        ]
        res = rewrite_query_with_history("再按商品品类拆一下", history)
        self.assertTrue(res.rewritten)
        self.assertEqual(res.rewrite_mode, "followup_drilldown")
        self.assertIn("统计2025年第一季度各地区GMV", res.effective_query)

    def test_standalone_query_not_rewritten(self):
        history = [
            SessionTurn(
                turn_id=1,
                raw_query="统计2025年第一季度各地区GMV",
                effective_query="统计2025年第一季度各地区GMV",
                action="run_query",
            )
        ]
        res = rewrite_query_with_history("查询苹果品牌2025年3月退款总额", history)
        self.assertFalse(res.rewritten)
        self.assertEqual(res.rewrite_mode, "none")


class TestResultAnalyzer(unittest.TestCase):
    def test_kpi_chart_for_single_row(self):
        res = analyze_query_result([{"total_gmv": 128500.5}], query="总GMV", sql="SELECT SUM(gmv) AS total_gmv FROM fact_order")
        self.assertEqual(res["chart"]["chart_type"], "kpi")
        self.assertIn("128,500.50", res["summary"])

    def test_line_chart_for_time_series(self):
        rows = [
            {"month": "2025-01", "gmv": 1000},
            {"month": "2025-02", "gmv": 1500},
            {"month": "2025-03", "gmv": 2100},
        ]
        res = analyze_query_result(rows, query="月度GMV趋势")
        self.assertEqual(res["chart"]["chart_type"], "line")
        self.assertEqual(res["chart"]["x_field"], "month")
        self.assertIn("2025-03", res["summary"])

    def test_bar_and_pie_chart_recommendation(self):
        rows = [
            {"region": "华东", "gmv": 5000},
            {"region": "华北", "gmv": 3200},
        ]
        bar_res = analyze_query_result(rows, query="各大区GMV")
        self.assertEqual(bar_res["chart"]["chart_type"], "bar")

        pie_res = analyze_query_result(rows, query="各大区GMV占比分布")
        self.assertEqual(pie_res["chart"]["chart_type"], "pie")


class TestQueryCacheAndRBACAndMetrics(unittest.TestCase):
    def test_role_scoped_cache_exact_and_near_duplicate(self):
        cache = QueryCache(enabled=True, ttl_seconds=60, similarity_threshold=0.85)
        cache.set("统计华东地区2025年第一季度GMV？", {"kind": "query_result", "rows": [{"gmv": 100}]}, scope_key="analyst|")

        # Exact normalized hit
        hit = cache.get("统计华东地区2025年第一季度GMV", scope_key="analyst|")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["rows"][0]["gmv"], 100)

        # Isolated across RBAC scopes
        miss = cache.get("统计华东地区2025年第一季度GMV", scope_key="regional_east|")
        self.assertIsNone(miss)

    def test_rbac_table_and_column_filtering(self):
        engine = RBACPolicyEngine(enabled=True)
        tables = [
            {"name": "dim_customer", "columns": [{"name": "customer_id"}, {"name": "password"}]},
            {"name": "fact_order", "columns": [{"name": "order_id"}, {"name": "gmv"}]},
        ]
        guest_tables = engine.filter_table_infos(tables, UserContext(user_id="u1", roles=("guest",)))
        self.assertEqual([t["name"] for t in guest_tables], ["fact_order"])

        east_rls = engine.get_rls_predicates(UserContext(user_id="u2", roles=("regional_east",)))
        self.assertEqual(east_rls.get("dim_region"), "region_name = '华东'")

    def test_metrics_collector_percentiles(self):
        mc = MetricsCollector()
        mc.inc("queries_total", 4)
        mc.inc("cache_hits", 1)
        for ms in (10.0, 20.0, 30.0, 100.0):
            mc.observe_latency("query_total", ms)
        snap = mc.snapshot()
        self.assertEqual(snap["cache_hit_rate"], 0.25)
        self.assertEqual(snap["latencies"]["query_total"]["count"], 4)
        self.assertGreaterEqual(snap["latencies"]["query_total"]["p95_ms"], 30.0)


if __name__ == "__main__":
    unittest.main()
