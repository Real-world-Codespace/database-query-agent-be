import pytest

from app.agent.charts import ChartSpec, DashboardSpec, KpiSpec, build_dashboard
from app.agent.sql_guard import UnsafeSQLError, validate_select
from app.security import decrypt, encrypt, hash_password, verify_password


@pytest.mark.parametrize("sql", [
    "SELECT 1",
    "WITH t AS (SELECT 1 AS a) SELECT a FROM t;",
    "SELECT a FROM x UNION SELECT a FROM y",
    "SELECT to_char(d, 'HH24:MI') FROM t WHERE name LIKE '%an%'",
])
def test_select_allowed(sql):
    assert validate_select(sql, "postgresql")


@pytest.mark.parametrize("sql", [
    "DELETE FROM users",
    "DROP TABLE users",
    "UPDATE users SET a = 1",
    "SELECT 1; DROP TABLE users",
    "WITH d AS (DELETE FROM users RETURNING *) SELECT * FROM d",
    "SELECT * INTO backup FROM users",
    "SELECT * FROM users FOR UPDATE",
    "SELECT pg_sleep(100)",
    "SELECT pg_read_file('/etc/passwd')",
    "SET ROLE postgres",
    "COPY users TO '/tmp/x'",
])
def test_unsafe_rejected(sql):
    with pytest.raises(UnsafeSQLError):
        validate_select(sql, "postgresql")


def test_dashboard_drops_invalid_and_computes_values():
    rows = [{"name": f"n{i}", "total": i} for i in range(1, 9)]
    spec = DashboardSpec(
        title="t",
        kpis=[KpiSpec(label="Tổng", column="total", aggregation="sum"),
              KpiSpec(label="x", column="name", aggregation="sum")],
        charts=[ChartSpec(type="pie", title="p", x="name", y="total"),
                ChartSpec(type="bar", title="bad", x="name", y="missing")],
    )
    result = build_dashboard(spec, ["name", "total"], rows)
    assert result["kpis"] == [{"label": "Tổng", "value": 36, "aggregation": "sum"}]
    assert [c["type"] for c in result["charts"]] == ["horizontal_bar"]


def test_secrets_roundtrip():
    assert decrypt(encrypt("bí mật")) == "bí mật"
    hashed = hash_password("abc")
    assert verify_password("abc", hashed) and not verify_password("abd", hashed)
    assert not verify_password("a" * 100, hashed)
