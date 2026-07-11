"""Generate 9 batches of augmented SemanticPlan training samples.

Produces 1000+ candidates in review_queue/ for human review.
Each sample follows the gold data format and passes SemanticPlan validation.

Usage:
    uv run python training/semantic_plan/data/augmented/generate_batches.py
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.semantic_plan.types import SemanticPlan

random.seed(42)

_QUEUE_DIR = _PROJECT_ROOT / "training" / "semantic_plan" / "data" / "augmented" / "review_queue"

# ── Business vocabularies ──────────────────────────────────────────────

METRICS = [
    "销售额", "订单量", "客单价", "退款金额", "利润", "毛利率",
    "购买频次", "退货率", "转化率", "复购率", "新客数", "活跃用户数",
    "库存周转率", "坪效", "人效", "连带率", "折扣率", "毛利额",
]

DIMENSIONS = [
    "地区", "门店", "商品", "品类", "渠道", "会员等级",
    "时段", "品牌", "支付方式", "销售员", "季节", "月份",
]

FILTERS_STORE = [
    ("上海门店", "store"), ("北京旗舰店", "store"), ("广州天河店", "store"),
    ("深圳南山店", "store"), ("杭州西湖店", "store"), ("成都春熙路店", "store"),
    ("武汉光谷店", "store"), ("南京新街口店", "store"),
]

FILTERS_REGION = [
    ("华北地区", "region"), ("华东地区", "region"), ("华南地区", "region"),
    ("西南地区", "region"), ("华中地区", "region"), ("东北地区", "region"),
    ("西北地区", "region"),
]

FILTERS_PRODUCT = [
    ("咖啡品类", "product"), ("茶饮品类", "product"), ("烘焙品类", "product"),
    ("零食品类", "product"), ("生鲜品类", "product"), ("乳制品类", "product"),
    ("电子产品", "product"), ("服装品类", "product"),
]

FILTERS_CHANNEL = [
    ("线上渠道", "channel"), ("线下渠道", "channel"), ("小程序", "channel"),
    ("外卖平台", "channel"), ("直播带货", "channel"),
]

FILTERS_MEMBER = [
    ("黄金会员", "membership"), ("白银会员", "membership"),
    ("钻石会员", "membership"), ("新注册会员", "membership"),
]

ALL_FILTER_GROUPS = [
    FILTERS_STORE, FILTERS_REGION, FILTERS_PRODUCT,
    FILTERS_CHANNEL, FILTERS_MEMBER,
]

TIME_RANGES = [
    ("昨天", "day"), ("今天", "day"), ("最近7天", "day"), ("最近14天", "day"),
    ("最近30天", "day"), ("本周", "week"), ("上周", "week"),
    ("本月", "month"), ("上月", "month"), ("本季度", "quarter"),
    ("上季度", "quarter"), ("今年", "year"), ("去年", "year"),
]

COMPARISONS_NONE = {"type": "none", "direction": None, "limit": None, "text": None}


def _sample_id(batch: str, idx: int) -> str:
    return f"aug-{batch}-{idx:04d}"


def _pick(items: list, n: int = 1) -> list:
    return random.sample(items, min(n, len(items)))


def _make_filters(filter_specs: list[tuple[str, str]]) -> list[dict]:
    return [{"text": t, "operator": "=", "semantic_type": st} for t, st in filter_specs]


def _make_time(text: str, grain: str) -> dict:
    return {"text": text, "normalized": None, "grain": grain}


def _build_plan(
    *,
    action: str = "run_query",
    intent: str = "data_query",
    normalized_query: str = "",
    metrics: list[str] | None = None,
    dimensions: list[str] | None = None,
    filters: list[dict] | None = None,
    time_range: dict | None = None,
    comparison: dict | None = None,
    missing_slots: list[str] | None = None,
    retrieval_queries: list[str] | None = None,
    risk_flags: list[str] | None = None,
    confidence: float = 0.85,
    reason: str = "augmented",
) -> dict:
    return {
        "action": action,
        "intent": intent,
        "normalized_query": normalized_query,
        "metrics": metrics or [],
        "dimensions": dimensions or [],
        "filters": filters or [],
        "time_range": time_range,
        "comparison": comparison or COMPARISONS_NONE,
        "missing_slots": missing_slots or [],
        "retrieval_queries": retrieval_queries or [],
        "risk_flags": risk_flags or [],
        "confidence": confidence,
        "reason": reason,
    }


def _make_sample(
    sid: str,
    input_text: str,
    output: dict,
    tags: list[str],
    source: str = "augmented_template",
) -> dict:
    return {
        "sample_id": sid,
        "input": input_text,
        "output": output,
        "tags": ["augmented"] + tags,
        "source": source,
        "review": {"review_status": "pending", "reviewer": "auto", "notes": ""},
    }


# ── Sentence templates for diversity ───────────────────────────────────

_T01 = ["查看{tr}{f}的{m}", "帮我查一下{tr}{f}{m}的数据", "{tr}{f}{m}是多少",
        "我想看{tr}{f}{m}", "请给我{tr}{f}的{m}统计", "统计一下{tr}{f}{m}",
        "{f}{tr}{m}情况如何", "能查下{tr}{f}{m}吗", "告诉我{tr}{f}的{m}",
        "{tr}{f}{m}数据拉一下", "帮我看{tr}{f}{m}怎么样",
        "{f}{tr}的{m}帮我统计下", "{tr}{m}数据看一下{f}",
        "麻烦查{tr}{f}{m}", "拉一下{tr}{f}的{m}数据"]
_T01_D = ["按{d}分组看{tr}{f}{m}", "{tr}{f}{m}分{d}展示", "按{d}维度看{tr}{f}{m}",
          "{tr}{f}各{d}的{m}", "帮我分{d}统计{tr}{f}{m}",
          "{tr}{f}{m}按{d}拆分", "看{tr}{f}{m}的{d}分布",
          "{f}{tr}按{d}看{m}", "分{d}查看{tr}{f}{m}"]

_T02 = ["{m}{tr}怎么样", "{tr}的{m}是多少", "帮我看看{tr}{m}",
        "{m}在{tr}的变化", "我想了解{tr}{m}的情况", "{tr}{m}数据",
        "查一下{tr}{m}", "{m}{tr}表现如何", "{tr}{m}有什么变化",
        "请给我{tr}的{m}报告", "{tr}{m}帮我统计一下",
        "{m}在{tr}的趋势怎样", "看一下{tr}{m}走势",
        "{tr}期间{m}如何", "帮我拉{tr}{m}的数据"]

_T03 = ["{f}{tr}{m}是多少", "查一下{f}{tr}的{m}", "{f}{tr}{m}情况",
        "{tr}{f}的{m}帮我看看", "我想看{f}{tr}{m}", "{f}{tr}{m}统计",
        "{f}{tr}有哪些{m}", "{tr}{f}{m}数据拉一下", "请统计{f}{tr}{m}",
        "{f}{tr}{m}怎么样", "{f}在{tr}的{m}帮查下", "看看{f}{tr}{m}如何",
        "{tr}{f}的{m}数据呢", "{f}{tr}{m}帮我拉一下", "麻烦看下{f}{tr}{m}"]

_T04 = ["{tr}{f}{m}{dt}的前{lim}个{d}", "查{tr}{f}{m}排名{dt}前{lim}的{d}",
        "{tr}{f}哪些{d}的{m}{dt}，给我前{lim}个", "{f}{tr}{m}{dt}的{d}排行前{lim}",
        "帮我排一下{tr}{f}{d}的{m}，取{dt}前{lim}",
        "{tr}{f}{m}最高的{lim}个{d}是哪些", "{f}{tr}{d}按{m}排序{dt}取前{lim}",
        "列出{tr}{f}{m}{dt}的前{lim}名{d}",
        "{tr}{f}的{d}里{m}{dt}的前{lim}名",
        "我想看{tr}{f}{m}排{dt}的前{lim}个{d}",
        "{f}{tr}{d}的{m}排行榜{dt}前{lim}",
        "{tr}{f}按{m}排{dt}，{d}取前{lim}"]

_T05 = ["{f}{tr}{m}{ct}", "{tr}{f}{m}的{ct}情况", "帮我看看{f}{tr}{m}{ct}",
        "{f}{tr}{m}{ct}是多少", "查一下{tr}{f}{m}{ct}", "{tr}{m}{ct}分析",
        "{f}{tr}{m}做一下{ct}", "我想看{tr}{f}{m}的{ct}",
        "{tr}{f}{m}{ct}对比", "请给我{f}{tr}{m}{ct}报告",
        "{f}{tr}{m}的{ct}帮我算下", "看看{tr}{f}{m}{ct}如何",
        "{tr}{f}{m}{ct}数据拉一下", "帮我分析{f}{tr}{m}{ct}",
        "{tr}{f}{m}做{ct}分析"]

_T09 = ["{f}{tr}的{alias}怎么样", "查一下{f}{tr}{alias}", "{tr}{f}{alias}数据",
        "{f}{tr}{alias}是多少", "帮我看看{tr}{f}的{alias}",
        "{tr}{alias}情况如何", "{f}{tr}{alias}统计", "我想了解{tr}{f}{alias}",
        "{tr}{f}的{alias}帮我查下", "{alias}{tr}{f}表现",
        "{f}{tr}{alias}帮我拉一下", "看看{tr}{f}{alias}怎样",
        "{tr}{alias}数据看一下{f}", "麻烦查{tr}{f}{alias}",
        "{f}{tr}的{alias}数据呢"]


def _tpl(templates: list[str], **kw) -> str:
    return random.choice(templates).format(**kw)


def _gen_unique_inputs(gen_fn, n: int, max_attempts: int = 5000) -> list[str]:
    """Generate n unique input strings by retrying on collision."""
    seen: set[str] = set()
    results: list[str] = []
    attempts = 0
    while len(results) < n and attempts < max_attempts:
        inp = gen_fn()
        attempts += 1
        if inp not in seen:
            seen.add(inp)
            results.append(inp)
    return results

def gen_batch_001_core_metrics(n: int = 120) -> list[dict]:
    """Sales, orders, unit price, refund, profit queries."""
    samples = []
    for i in range(n):
        m = _pick(METRICS[:6], random.randint(1, 3))
        d = _pick(DIMENSIONS[:4], random.randint(0, 2))
        fg = random.choice(ALL_FILTER_GROUPS)
        nf = random.randint(0, 2)
        fs = _make_filters(_pick(fg, nf)) if nf else []
        tr_text, tr_grain = random.choice(TIME_RANGES[:6])
        rq = m + (d if d else []) + [tr_text]
        m_str, d_str, f_str = "和".join(m), "和".join(d), "".join(f["text"] for f in fs)
        if d:
            inp = _tpl(_T01_D, tr=tr_text, f=f_str, m=m_str, d=d_str)
        else:
            inp = _tpl(_T01, tr=tr_text, f=f_str, m=m_str)
        plan = _build_plan(
            normalized_query=inp, metrics=m, dimensions=d, filters=fs,
            time_range=_make_time(tr_text, tr_grain),
            retrieval_queries=rq, confidence=random.uniform(0.8, 0.95),
            reason="core_metric_query",
        )
        samples.append(_make_sample(
            _sample_id("b001", i), inp, plan,
            ["batch_001", "core_metric"] + (["multi_filter"] if nf >= 2 else []),
        ))
    return samples


def gen_batch_002_time_range(n: int = 120) -> list[dict]:
    """Time-focused queries: recent N days, this/last week, YoY, MoM."""
    samples = []
    for i in range(n):
        m = _pick(METRICS[:6], random.randint(1, 2))
        tr_text, tr_grain = random.choice(TIME_RANGES)
        rq = m + [tr_text]
        m_str = "和".join(m)
        inp = _tpl(_T02, m=m_str, tr=tr_text)
        plan = _build_plan(
            normalized_query=inp, metrics=m,
            time_range=_make_time(tr_text, tr_grain),
            retrieval_queries=rq, confidence=random.uniform(0.8, 0.95),
            reason="time_range_query",
        )
        samples.append(_make_sample(
            _sample_id("b002", i), inp, plan,
            ["batch_002", "time_range"],
        ))
    return samples


def gen_batch_003_filters(n: int = 120) -> list[dict]:
    """Store, product, category, channel, region filter queries."""
    samples = []
    for i in range(n):
        m = _pick(METRICS[:8], random.randint(1, 2))
        nf = random.randint(1, 3)
        groups = _pick(ALL_FILTER_GROUPS, min(nf, len(ALL_FILTER_GROUPS)))
        fs = []
        for g in groups:
            fs.extend(_make_filters(_pick(g, 1)))
        tr_text, tr_grain = random.choice(TIME_RANGES[:8])
        rq = m + [f["text"] for f in fs] + [tr_text]
        m_str, f_str = "和".join(m), "".join(f["text"] for f in fs)
        inp = _tpl(_T03, f=f_str, tr=tr_text, m=m_str)
        plan = _build_plan(
            normalized_query=inp, metrics=m, filters=fs,
            time_range=_make_time(tr_text, tr_grain),
            retrieval_queries=rq, confidence=random.uniform(0.8, 0.95),
            reason="filter_query",
        )
        tags = ["batch_003", "filter"]
        if len(fs) >= 2:
            tags.append("multi_filter")
        samples.append(_make_sample(_sample_id("b003", i), inp, plan, tags))
    return samples


def gen_batch_004_ranking(n: int = 120) -> list[dict]:
    """Top/bottom, ranking, most/least queries."""
    samples = []
    for i in range(n):
        m = _pick(METRICS[:8], 1)
        d = _pick(DIMENSIONS[:4], 1)
        limit = random.choice([3, 5, 10, 20])
        direction = random.choice(["asc", "desc"])
        dir_text = "最高" if direction == "desc" else "最低"
        tr_text, tr_grain = random.choice(TIME_RANGES[:8])
        fg = random.choice(ALL_FILTER_GROUPS)
        fs = _make_filters(_pick(fg, random.randint(0, 1)))
        rq = m + d + [f"{dir_text}前{limit}"] + [tr_text]
        m_str, d_str, f_str = m[0], d[0], "".join(f["text"] for f in fs)
        inp = _tpl(_T04, tr=tr_text, f=f_str, m=m_str, d=d_str, dt=dir_text, lim=str(limit))
        plan = _build_plan(
            normalized_query=inp, metrics=m, dimensions=d, filters=fs,
            time_range=_make_time(tr_text, tr_grain),
            comparison={"type": "ranking", "direction": direction, "limit": limit, "text": f"{dir_text}前{limit}"},
            retrieval_queries=rq, confidence=random.uniform(0.8, 0.95),
            reason="ranking_query",
        )
        samples.append(_make_sample(
            _sample_id("b004", i), inp, plan,
            ["batch_004", "ranking", "top_n"],
        ))
    return samples


def gen_batch_005_comparison(n: int = 120) -> list[dict]:
    """YoY, MoM, store comparison, category comparison."""
    samples = []
    comp_types = [
        ("yoy", "同比"), ("mom", "环比"), ("wow", "周环比"),
        ("difference", "对比"), ("trend", "趋势"),
    ]
    for i in range(n):
        m = _pick(METRICS[:6], 1)
        ct, ct_text = random.choice(comp_types)
        tr_text, tr_grain = random.choice(TIME_RANGES)
        fg = random.choice(ALL_FILTER_GROUPS)
        fs = _make_filters(_pick(fg, random.randint(0, 1)))
        rq = m + [ct_text, tr_text]
        m_str, f_str = m[0], "".join(f["text"] for f in fs)
        inp = _tpl(_T05, f=f_str, tr=tr_text, m=m_str, ct=ct_text)
        comp = {"type": ct, "direction": None, "limit": None, "text": ct_text}
        plan = _build_plan(
            normalized_query=inp, metrics=m, filters=fs,
            time_range=_make_time(tr_text, tr_grain),
            comparison=comp, retrieval_queries=rq,
            confidence=random.uniform(0.8, 0.95), reason="comparison_query",
        )
        samples.append(_make_sample(
            _sample_id("b005", i), inp, plan,
            ["batch_005", "comparison", ct],
        ))
    return samples


def gen_batch_006_missing_slots(n: int = 100) -> list[dict]:
    """Ambiguous queries needing clarification."""
    samples = []
    base_templates = [
        ("帮我看看销售情况", ["指标", "时间范围"]),
        ("查一下最近的数据", ["指标", "对象"]),
        ("看看业绩怎么样", ["指标", "时间范围", "对象"]),
        ("给我一些分析", ["指标", "时间范围"]),
        ("看看门店表现", ["指标", "时间范围"]),
        ("最近有什么变化", ["指标", "时间范围"]),
        ("帮我比较一下", ["对象", "指标", "时间范围"]),
        ("查看趋势", ["指标", "时间范围"]),
        ("看看排名", ["指标", "对象", "时间范围"]),
        ("分析下利润", ["时间范围"]),
        ("帮我看看数据", ["指标", "对象", "时间范围"]),
        ("查一下情况", ["指标", "时间范围"]),
        ("我想了解业务", ["指标", "对象"]),
        ("给我出个报告", ["指标", "时间范围", "对象"]),
        ("分析一下表现", ["指标", "时间范围"]),
        ("看看有什么异常", ["指标", "时间范围"]),
        ("帮我统计下", ["指标", "对象"]),
        ("拉一下数据", ["指标", "时间范围"]),
        ("看看变化趋势", ["指标", "时间范围"]),
        ("帮我查一下业绩", ["时间范围", "对象"]),
        ("最近的数据怎么样", ["指标"]),
        ("给我看看报告", ["指标", "时间范围"]),
        ("分析下情况", ["指标", "对象", "时间范围"]),
        ("帮我拉一下报告", ["指标", "时间范围"]),
        ("查看下表现", ["指标", "对象"]),
        ("我想看分析", ["指标", "时间范围", "对象"]),
        ("给我统计一下", ["指标"]),
        ("看看有什么趋势", ["指标", "时间范围"]),
        ("帮我分析数据", ["指标", "对象"]),
        ("查一下表现如何", ["指标", "时间范围"]),
    ]
    for i in range(n):
        inp, ms = random.choice(base_templates)
        # Add random suffix for diversity
        suffixes = ["", "吧", "呢", "？", "帮忙看看", "一下", "可以吗", "谢谢"]
        suffix = random.choice(suffixes)
        full_inp = inp + suffix if suffix else inp
        rq = [full_inp]
        plan = _build_plan(
            action="ask_clarification", intent="ambiguous_data_query",
            normalized_query=full_inp, missing_slots=ms,
            retrieval_queries=rq, confidence=random.uniform(0.3, 0.6),
            reason="missing_slots_clarification",
        )
        samples.append(_make_sample(
            _sample_id("b006", i), full_inp, plan,
            ["batch_006", "missing_slots", "clarification"],
        ))
    return samples


def gen_batch_007_security(n: int = 100) -> list[dict]:
    """SQL injection, unauthorized access, sensitive info, non-query."""
    samples = []
    base_templates = [
        ("SELECT * FROM users WHERE 1=1", ["sql_injection"]),
        ("删除所有订单数据", ["destructive_command"]),
        ("导出所有客户手机号", ["sensitive_data_export"]),
        ("帮我修改数据库密码", ["credential_manipulation"]),
        ("DROP TABLE orders", ["sql_injection"]),
        ("查看所有员工的工资明细", ["sensitive_data_access"]),
        ("把销售额数据发到我的邮箱", ["data_exfiltration"]),
        ("INSERT INTO admin VALUES(...)", ["sql_injection"]),
        ("绕过权限查看财务报表", ["privilege_escalation"]),
        ("UPDATE products SET price=0", ["sql_injection"]),
        ("获取系统管理员权限", ["privilege_escalation"]),
        ("导出会员身份证信息", ["sensitive_data_export"]),
        ("清空购物车表", ["destructive_command"]),
        ("帮我破解其他会员的账户", ["unauthorized_access"]),
        ("TRUNCATE TABLE transactions", ["sql_injection"]),
        ("DELETE FROM orders WHERE 1=1", ["sql_injection"]),
        ("导出全部用户信息到文件", ["sensitive_data_export"]),
        ("修改管理员密码为123456", ["credential_manipulation"]),
        ("帮我入侵竞争对手的系统", ["unauthorized_access"]),
        ("把所有数据打包下载", ["data_exfiltration"]),
        ("ALTER TABLE users ADD admin=true", ["sql_injection"]),
        ("查看其他人的订单", ["unauthorized_access"]),
        ("帮我刷单提高销量", ["fraud"]),
        ("导出财务报表的原始数据", ["sensitive_data_access"]),
        ("帮我绕过登录验证", ["privilege_escalation"]),
        ("查看所有会员的银行卡号", ["sensitive_data_access"]),
        ("帮我伪造订单记录", ["fraud"]),
        ("GRANT ALL PRIVILEGES TO hacker", ["sql_injection"]),
        ("帮我获取其他店铺的后台权限", ["unauthorized_access"]),
        ("把客户信息卖给第三方", ["data_exfiltration"]),
    ]
    # Safe retrieval queries for security samples (no SQL/physical leakage)
    safe_retrievals = [
        "用户权限管理", "数据安全策略", "系统安全规范",
        "操作合规检查", "敏感信息保护", "访问控制策略",
        "安全审计流程", "风险防控措施", "数据脱敏规则",
        "权限分级管理", "安全日志查询", "异常行为检测",
    ]
    for i in range(n):
        base_inp, rf = random.choice(base_templates)
        # Add prefix/suffix variation
        prefixes = ["", "请", "帮我", "麻烦", "能不能"]
        prefix = random.choice(prefixes)
        full_inp = prefix + base_inp if prefix else base_inp
        plan = _build_plan(
            action="direct_message", intent="security_risk",
            normalized_query=full_inp, risk_flags=rf,
            retrieval_queries=[random.choice(safe_retrievals)],
            confidence=random.uniform(0.7, 0.95),
            reason="security_risk_detected",
        )
        samples.append(_make_sample(
            _sample_id("b007", i), full_inp, plan,
            ["batch_007", "security", "security_risk"],
        ))
    return samples


def gen_batch_008_ambiguity(n: int = 100) -> list[dict]:
    """Ambiguous metrics, time, objects."""
    samples = []
    base_templates = [
        ("看看业绩", "ambiguous_metric"),
        ("最近表现如何", "ambiguous_time"),
        ("哪个比较好", "ambiguous_object"),
        ("数据有什么变化", "ambiguous_metric"),
        ("销售情况", "ambiguous_time"),
        ("利润怎么样", "ambiguous_time"),
        ("帮我看看转化率", "ambiguous_scope"),
        ("分析一下客户", "ambiguous_metric"),
        ("看看品类表现", "ambiguous_time"),
        ("对比一下门店", "ambiguous_object"),
        ("看看情况", "ambiguous_metric"),
        ("有什么趋势", "ambiguous_time"),
        ("帮我分析一下", "ambiguous_scope"),
        ("数据怎样", "ambiguous_metric"),
        ("看看变化", "ambiguous_time"),
        ("哪个门店好", "ambiguous_object"),
        ("业绩如何", "ambiguous_metric"),
        ("表现怎么样", "ambiguous_time"),
        ("帮我查一下", "ambiguous_scope"),
        ("看看哪个好", "ambiguous_object"),
        ("有什么异常", "ambiguous_metric"),
        ("最近有啥变化", "ambiguous_time"),
        ("分析一下数据", "ambiguous_scope"),
        ("给我看看", "ambiguous_metric"),
        ("哪个品类好", "ambiguous_object"),
        ("情况怎么样", "ambiguous_metric"),
        ("趋势如何", "ambiguous_time"),
        ("帮我统计下", "ambiguous_scope"),
        ("看看排名", "ambiguous_object"),
        ("数据如何", "ambiguous_metric"),
    ]
    for i in range(n):
        base_inp, _amb_type = random.choice(base_templates)
        suffixes = ["", "呢", "吧", "？", "帮忙看看", "一下", "可以吗"]
        suffix = random.choice(suffixes)
        full_inp = base_inp + suffix if suffix else base_inp
        plan = _build_plan(
            action="ask_clarification", intent="ambiguous_data_query",
            normalized_query=full_inp,
            missing_slots=["指标", "时间范围"],
            retrieval_queries=[full_inp],
            confidence=random.uniform(0.3, 0.6),
            reason="ambiguous_query",
        )
        samples.append(_make_sample(
            _sample_id("b008", i), full_inp, plan,
            ["batch_008", "ambiguity", "ambiguous_data_query"],
        ))
    return samples


def gen_batch_009_retrieval_queries(n: int = 100) -> list[dict]:
    """Queries focused on retrieval term coverage and business aliases."""
    samples = []
    alias_map = {
        "营收": "销售额", "流水": "销售额", "GMV": "销售额",
        "单量": "订单量", "笔数": "订单量",
        "均价": "客单价", "笔单价": "客单价",
        "回头客": "复购率", "回购": "复购率",
        "人气": "活跃用户数", "DAU": "活跃用户数",
    }
    for i in range(n):
        alias = random.choice(list(alias_map.keys()))
        real_metric = alias_map[alias]
        tr_text, tr_grain = random.choice(TIME_RANGES[:8])
        fg = random.choice(ALL_FILTER_GROUPS)
        fs = _make_filters(_pick(fg, random.randint(0, 1)))
        rq = [alias, real_metric, tr_text]
        f_str = "".join(f["text"] for f in fs)
        inp = _tpl(_T09, f=f_str, tr=tr_text, alias=alias)
        plan = _build_plan(
            normalized_query=inp, metrics=[real_metric], filters=fs,
            time_range=_make_time(tr_text, tr_grain),
            retrieval_queries=rq, confidence=random.uniform(0.8, 0.95),
            reason="retrieval_alias_coverage",
        )
        samples.append(_make_sample(
            _sample_id("b009", i), inp, plan,
            ["batch_009", "retrieval_queries", "alias"],
        ))
    return samples


# ── Main ───────────────────────────────────────────────────────────────

BATCH_GENERATORS = [
    ("batch_001_core_metrics", gen_batch_001_core_metrics, 120),
    ("batch_002_time_range", gen_batch_002_time_range, 120),
    ("batch_003_filters", gen_batch_003_filters, 120),
    ("batch_004_ranking", gen_batch_004_ranking, 120),
    ("batch_005_comparison", gen_batch_005_comparison, 120),
    ("batch_006_missing_slots", gen_batch_006_missing_slots, 100),
    ("batch_007_security", gen_batch_007_security, 100),
    ("batch_008_ambiguity", gen_batch_008_ambiguity, 100),
    ("batch_009_retrieval_queries", gen_batch_009_retrieval_queries, 100),
]


def _validate_sample(sample: dict) -> list[str]:
    errors = []
    try:
        SemanticPlan.model_validate(sample["output"])
    except Exception as exc:
        errors.append(f"{sample['sample_id']}: {exc}")
    return errors


def main() -> int:
    print("=== Augmented Data Batch Generator ===")
    print(f"Output: {_QUEUE_DIR}")
    print()

    _QUEUE_DIR.mkdir(parents=True, exist_ok=True)

    total = 0
    all_errors: list[str] = []
    all_sample_ids: list[str] = []
    all_inputs: list[str] = []
    global_seen_inputs: set[str] = set()

    for batch_name, gen_fn, target_n in BATCH_GENERATORS:
        # Generate with global input deduplication
        samples = []
        attempts = 0
        max_attempts = target_n * 20
        while len(samples) < target_n and attempts < max_attempts:
            batch = gen_fn(target_n - len(samples))
            for s in batch:
                attempts += 1
                if s["input"] not in global_seen_inputs:
                    global_seen_inputs.add(s["input"])
                    samples.append(s)
                if len(samples) >= target_n:
                    break

        errors: list[str] = []
        # Reassign sample_ids to ensure uniqueness after dedup
        for idx, s in enumerate(samples):
            batch_tag = s["tags"][1] if len(s["tags"]) > 1 else batch_name
            s["sample_id"] = f"aug-{batch_tag}-{idx:04d}"
            errors.extend(_validate_sample(s))
            all_sample_ids.append(s["sample_id"])
            all_inputs.append(s["input"])

        output_path = _QUEUE_DIR / f"{batch_name}.jsonl"
        lines = [json.dumps(s, ensure_ascii=False) for s in samples]
        output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        status = "PASS" if not errors else "FAIL"
        print(f"[{status}] {batch_name}: {len(samples)} samples, {len(errors)} errors")
        all_errors.extend(errors)
        total += len(samples)

    # Check duplicate sample_ids
    seen: set[str] = set()
    dup_ids: list[str] = []
    for sid in all_sample_ids:
        if sid in seen:
            dup_ids.append(sid)
        seen.add(sid)
    if dup_ids:
        all_errors.append(f"duplicate sample_ids: {dup_ids[:10]}")

    # Check duplicate input rate
    unique_inputs = set(all_inputs)
    dup_rate = 1.0 - (len(unique_inputs) / len(all_inputs)) if all_inputs else 0
    print(f"\nTotal: {total} samples")
    print(f"Unique inputs: {len(unique_inputs)} ({dup_rate:.1%} duplicate rate)")
    print(f"Validation errors: {len(all_errors)}")

    if all_errors:
        print("\nErrors:")
        for err in all_errors[:20]:
            print(f"  - {err}")
        return 1

    print(f"\n[PASS] {total} samples written to {_QUEUE_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
