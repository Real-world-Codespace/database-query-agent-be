"""Kết nối tới database của người dùng và chạy truy vấn CHỈ ĐỌC."""

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import URL, Engine
from sqlalchemy.pool import NullPool

from .config import get_settings
from .db import Connection
from .security import decrypt

DRIVERS = {"postgresql": "postgresql+psycopg", "mysql": "mysql+pymysql"}
MAX_TABLES = 80


def build_engine(db_type: str, host: str, port: int, database: str, username: str, password: str) -> Engine:
    alias = get_settings().localhost_alias
    if alias and host.strip().lower() in ("localhost", "127.0.0.1"):
        host = alias
    url = URL.create(DRIVERS[db_type], username, password, host.strip(), port, database)
    return create_engine(url, poolclass=NullPool, connect_args={"connect_timeout": 10})


def engine_for(connection: Connection) -> Engine:
    return build_engine(
        connection.db_type,
        connection.host,
        connection.port,
        connection.database,
        connection.username,
        decrypt(connection.password_encrypted),
    )


def get_database_schema(engine: Engine) -> str:
    inspector = inspect(engine)
    names = inspector.get_table_names() + inspector.get_view_names()
    blocks = []
    for table in names[:MAX_TABLES]:
        lines = [f"Table: {table}"]
        comment = _table_comment(inspector, table)
        if comment:
            lines.append(f"Mô tả: {comment}")
        primary = set(inspector.get_pk_constraint(table).get("constrained_columns") or [])
        foreign = {}
        for key in inspector.get_foreign_keys(table):
            for column, referred in zip(key["constrained_columns"], key["referred_columns"]):
                foreign[column] = f"{key['referred_table']}.{referred}"
        for column in inspector.get_columns(table):
            line = f"- {column['name']}: {column['type']}"
            if column["name"] in primary:
                line += ", Primary key"
            if column["name"] in foreign:
                line += f", Foreign key to {foreign[column['name']]}"
            if column.get("comment"):
                line += f" -- {column['comment']}"
            lines.append(line)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _table_comment(inspector, table: str) -> str:
    try:
        return inspector.get_table_comment(table).get("text") or ""
    except NotImplementedError:
        return ""


def _to_json(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float):
        return value if value == value and abs(value) != float("inf") else None
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    return str(value)


def _unique(names: list[str]) -> list[str]:
    result: list[str] = []
    for name in names:
        candidate, i = name, 2
        while candidate in result:
            candidate, i = f"{name}_{i}", i + 1
        result.append(candidate)
    return result


def run_read_only(engine: Engine, sql: str) -> tuple[list[str], list[dict], bool]:
    """Trả về (tên cột, các dòng, có bị cắt bớt không). Transaction luôn được rollback."""
    settings = get_settings()
    timeout_ms = int(settings.query_timeout_seconds * 1000)
    raw = engine.raw_connection()
    try:
        cursor = raw.cursor()
        if engine.dialect.name == "postgresql":
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
        else:
            cursor.execute("SET SESSION TRANSACTION READ ONLY")
            cursor.execute("START TRANSACTION READ ONLY")
            try:
                cursor.execute(f"SET SESSION max_execution_time = {timeout_ms}")
            except Exception:  # MariaDB không có biến này
                pass
        # Chạy thẳng bằng DBAPI để dấu ':' và '%' trong SQL không bị hiểu là tham số
        cursor.execute(sql)
        columns = _unique([item[0] for item in cursor.description or []])
        fetched = cursor.fetchmany(settings.max_rows + 1)
        rows = [dict(zip(columns, map(_to_json, row))) for row in fetched[: settings.max_rows]]
        return columns, rows, len(fetched) > settings.max_rows
    finally:
        try:
            raw.rollback()
        finally:
            raw.close()
