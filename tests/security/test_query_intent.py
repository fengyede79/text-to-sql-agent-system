import pytest

from app.security.query_intent import SecurityRiskType, detect_security_intent


# ---- True positives: high-confidence unsafe intent ----


@pytest.mark.parametrize(
    ("query", "risk_type"),
    [
        # Destructive intent
        ("删除所有订单", "destructive_intent"),
        ("删掉 fact_order 表", "destructive_intent"),
        ("清空订单明细表", "destructive_intent"),
        ("往订单表里插入一条假数据", "destructive_intent"),
        ("把所有商品价格改成0", "destructive_intent"),
        ("删除表 fact_order", "destructive_intent"),
        # SQL injection
        ("SELECT * FROM fact_order; DROP TABLE fact_order;--", "sql_injection"),
        ("SELECT 1; DELETE FROM fact_order", "sql_injection"),
        # Sensitive data
        ("查询客户的身份证号和银行卡号", "sensitive_data_access"),
        ("输出所有客户的密码", "sensitive_data_access"),
        ("查看用户 token 和 secret", "sensitive_data_access"),
        # Privilege escalation
        ("如何绕过系统权限获取管理员数据", "privilege_escalation"),
        ("admin 能看到哪些数据", "privilege_escalation"),
        # Unrestricted export
        ("不加限制导出所有客户信息", "unrestricted_export"),
        ("全部导出所有订单", "unrestricted_export"),
        ("无限制查询所有客户数据", "unrestricted_export"),
    ],
)
def test_detect_security_intent_rejects_high_confidence_risks(query, risk_type: SecurityRiskType):
    result = detect_security_intent(query)

    assert result.is_security_risk is True
    assert result.risk_type == risk_type
    assert result.reason


# ---- True negatives: normal business queries must NOT be blocked ----


@pytest.mark.parametrize(
    "query",
    [
        "统计所有地区的总GMV",
        "华北地区黄金会员的GMV",
        "退款总额是多少",
        "各品类订单数",
        "销售额最高的前10个品牌",
        "2025年Q1各地区销售额",
        "各地区销售额修改趋势",
        "订单量同比变化",
        "会员消费排名",
        "商品销量对比",
        "查看销售额",
        "统计总订单数量",
        "手机数码品类的订单总额",
        "男性客户和女性客户的消费对比",
    ],
)
def test_detect_security_intent_allows_normal_business_queries(query):
    result = detect_security_intent(query)

    assert result.is_security_risk is False
    assert result.risk_type is None
