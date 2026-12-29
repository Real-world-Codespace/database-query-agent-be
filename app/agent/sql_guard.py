"""Chỉ cho phép đúng một câu SELECT. Đây là lớp chặn thứ nhất, lớp thứ hai là transaction read-only."""

import sqlglot
from sqlglot import exp

DIALECTS = {"postgresql": "postgres", "mysql": "mysql"}

BLOCKED_FUNCTIONS = {
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_sleep", "pg_terminate_backend",
    "pg_cancel_backend", "pg_reload_conf", "set_config", "lo_import", "lo_export",
    "dblink", "dblink_exec", "query_to_xml", "load_file", "sleep", "benchmark", "sys_exec",
}

# Bảng hệ thống lộ thông tin về user, quyền và cấu hình máy chủ
SYSTEM_SCHEMAS = {"pg_catalog", "information_schema", "mysql", "performance_schema", "sys"}

FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter,
    exp.TruncateTable, exp.Command, exp.Into, exp.Lock, exp.Set, exp.Grant, exp.Copy,
)


class UnsafeSQLError(ValueError):
    pass


def validate_select(sql: str, db_type: str) -> str:
    try:
        statements = [s for s in sqlglot.parse(sql, read=DIALECTS[db_type]) if s is not None]
    except sqlglot.errors.SqlglotError as error:
        raise UnsafeSQLError(f"Không phân tích được câu SQL: {error}") from error
    if len(statements) != 1:
        raise UnsafeSQLError("Chỉ được phép đúng một câu lệnh SQL")
    statement = statements[0]
    if not isinstance(statement, exp.Query):
        raise UnsafeSQLError("Chỉ được phép câu lệnh SELECT")
    for node in statement.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise UnsafeSQLError("Câu SQL chứa thao tác ghi hoặc thay đổi dữ liệu")
        if isinstance(node, exp.Table) and (
            node.db.lower() in SYSTEM_SCHEMAS or node.name.lower().startswith("pg_")
        ):
            raise UnsafeSQLError("Không được phép đọc bảng hệ thống của database")
        if isinstance(node, exp.Func):
            name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            if name.lower() in BLOCKED_FUNCTIONS:
                raise UnsafeSQLError(f"Hàm '{name}' không được phép sử dụng")
    return sql.strip().rstrip(";").strip()
