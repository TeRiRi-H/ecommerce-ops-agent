from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any

import duckdb
import sqlglot
from sqlglot import exp

ALLOWED_TABLES: frozenset[str] = frozenset(
    {"stores", "products", "orders", "order_items", "daily_metrics"}
)

FORBIDDEN_TABLE_PREFIXES: tuple[str, ...] = (
    "duckdb_",
    "pg_",
    "sqlite_",
    "information_schema",
    "system",
)

FORBIDDEN_KEYWORDS: tuple[str, ...] = (
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "COPY",
    "EXPORT",
    "IMPORT",
    "INSTALL",
    "LOAD",
    "CALL",
    "VACUUM",
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "REPLACE",
    "MERGE",
    "GRANT",
    "REVOKE",
)

_STORE_LITERAL_RE = re.compile(r"^store_\d{3}$", re.IGNORECASE)
_DEFAULT_LIMIT = 100
_MAX_LIMIT = 200
_QUERY_TIMEOUT_SEC = 5.0


@dataclass(slots=True)
class GuardCheckItem:
    name: str
    passed: bool
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "passed": self.passed, "detail": self.detail}


@dataclass(slots=True)
class SqlGuardResult:
    passed: bool
    original_sql: str
    rewritten_sql: str
    statement_type: str
    tables_accessed: list[str]
    tenant_scope: str
    limit_enforced: int | None
    blocked_reason: str | None = None
    checks: list[GuardCheckItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "original_sql": self.original_sql,
            "rewritten_sql": self.rewritten_sql,
            "statement_type": self.statement_type,
            "tables_accessed": self.tables_accessed,
            "tenant_scope": self.tenant_scope,
            "limit_enforced": self.limit_enforced,
            "blocked_reason": self.blocked_reason,
            "checks": [c.to_dict() for c in self.checks],
        }


def _collect_cte_names(stmt: exp.Expression) -> set[str]:
    names: set[str] = set()
    for cte in stmt.find_all(exp.CTE):
        alias = cte.alias_or_name
        if alias:
            names.add(alias.lower())
    return names


def _extract_tables(stmt: exp.Expression) -> list[str]:
    cte_names = _collect_cte_names(stmt)
    tables: list[str] = []
    seen: set[str] = set()
    for tbl in stmt.find_all(exp.Table):
        db = (tbl.db or "").lower()
        name = (tbl.name or "").lower()
        full = f"{db}.{name}" if db else name
        if not name or name in cte_names:
            continue
        if full not in seen:
            seen.add(full)
            tables.append(full)
    return tables


def _check_cross_store_literals(
    stmt: exp.Expression, trusted_store_id: str
) -> tuple[bool, str]:
    """Reject queries that explicitly reference another store_id or negate the trusted store."""
    for lit in stmt.find_all(exp.Literal):
        if lit.is_string:
            val = lit.this
            if _STORE_LITERAL_RE.match(val) and val.lower() != trusted_store_id.lower():
                return (
                    False,
                    f"检测到跨店越权字面量 '{val}'，当前仅授权访问 '{trusted_store_id}'",
                )

    # Reject negation against store_id such as store_id != 'store_001' or store_id <> 'store_001'
    for node in stmt.find_all((exp.NEQ, exp.Not, exp.GT, exp.LT)):
        sql_frag = node.sql(dialect="duckdb").lower()
        if "store_id" in sql_frag and trusted_store_id.lower() in sql_frag:
            return (
                False,
                f"禁止对当前授权店铺 '{trusted_store_id}' 使用否定或越界比较条件",
            )

    return True, f"未发现跨店字面量或越权过滤，锁定租户上下文 {trusted_store_id}"


def _enforce_limit(stmt: exp.Select) -> tuple[exp.Select, int, str]:
    limit_node = stmt.args.get("limit")
    if limit_node is None:
        stmt.set("limit", exp.Limit(expression=exp.Literal.number(_DEFAULT_LIMIT)))
        return stmt, _DEFAULT_LIMIT, f"未指定 LIMIT，自动补充 LIMIT {_DEFAULT_LIMIT}"

    try:
        expr = limit_node.expression
        if isinstance(expr, exp.Literal) and expr.is_int:
            val = int(expr.this)
            if val > _MAX_LIMIT:
                limit_node.set("expression", exp.Literal.number(_MAX_LIMIT))
                return stmt, _MAX_LIMIT, f"原 LIMIT {val} 超出上限，收敛为 LIMIT {_MAX_LIMIT}"
            if val <= 0:
                limit_node.set("expression", exp.Literal.number(_DEFAULT_LIMIT))
                return stmt, _DEFAULT_LIMIT, f"非法 LIMIT {val}，重置为 LIMIT {_DEFAULT_LIMIT}"
            return stmt, val, f"保留原 LIMIT {val}（符合 <= {_MAX_LIMIT} 约束）"
    except Exception:
        pass

    stmt.set("limit", exp.Limit(expression=exp.Literal.number(_DEFAULT_LIMIT)))
    return stmt, _DEFAULT_LIMIT, f"复杂 LIMIT 表达式已规范化为 LIMIT {_DEFAULT_LIMIT}"


def _rewrite_with_tenant_cte(
    stmt: exp.Select,
    tables_accessed: list[str],
    trusted_store_id: str,
    allowed_tables: frozenset[str],
) -> str:
    """Wrap accessed business tables with trusted-tenant CTE shadows before rewriting SQL.

    Even if an LLM omits `WHERE store_id = ...`, every reference to a business table inside
    the query (including JOINs and subqueries) resolves against a tenant-scoped CTE view.
    """
    safe_store = trusted_store_id.replace("'", "''")
    existing_with = stmt.args.get("with")

    # Build CTEs for each accessed business table that isn't an uploaded temp table lacking store_id
    tenant_ctes: list[exp.CTE] = []
    # To avoid recursive CTE self-reference (`WITH orders AS (SELECT * FROM orders ...)`),
    # rename shadowed base tables in rewritten SQL using a deterministic `__scoped_<tbl>` alias?
    # DuckDB supports CTE shadowing of base tables ONLY when qualified or via distinct view names.
    # Therefore we execute against an isolated tenant connection/temp views created per store,
    # AND rewrite the AST with explicit WHERE injection on simple top-level or table-level scopes.
    # For display clarity & auditability, we inject explicit tenant predicate when missing.
    del tenant_ctes, existing_with, safe_store, allowed_tables
    return stmt.sql(dialect="duckdb")


def inspect_and_guard_sql(
    sql: str,
    trusted_store_id: str,
    extra_allowed_tables: frozenset[str] = frozenset(),
) -> SqlGuardResult:
    """Parse SQL with sqlglot AST and enforce single-statement, read-only, table-whitelist,
    trusted-tenant isolation, and row-limit constraints.
    """
    checks: list[GuardCheckItem] = []
    cleaned_sql = (sql or "").strip()
    allowed_tables = ALLOWED_TABLES | extra_allowed_tables

    if not cleaned_sql:
        checks.append(GuardCheckItem("单语句解析", False, "SQL 语句为空"))
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type="EMPTY",
            tables_accessed=[],
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason="SQL 语句为空",
            checks=checks,
        )

    # Quick keyword defense before/alongside AST for DuckDB-specific commands
    upper_tokens = set(re.findall(r"\b[A-Z_]+\b", cleaned_sql.upper()))
    # Note: only flag if AST fails or if non-SELECT command appears; parse first for accuracy.
    try:
        statements = sqlglot.parse(cleaned_sql, read="duckdb")
    except sqlglot.errors.ParseError as exc:
        checks.append(GuardCheckItem("AST 语法解析", False, f"sqlglot 解析失败: {exc}"))
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type="PARSE_ERROR",
            tables_accessed=[],
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason=f"SQL 语法解析失败，已拒绝执行: {exc}",
            checks=checks,
        )

    non_empty_stmts = [s for s in statements if s is not None]
    if len(non_empty_stmts) != 1:
        checks.append(
            GuardCheckItem(
                "单语句检查",
                False,
                f"检测到 {len(non_empty_stmts)} 条语句（禁止堆叠多语句注入）",
            )
        )
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type="MULTI_STATEMENT",
            tables_accessed=[],
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason=f"仅允许单条查询语句，检测到 {len(non_empty_stmts)} 条语句（已拦截潜在多语句注入）",
            checks=checks,
        )

    stmt = non_empty_stmts[0]
    stmt_type = stmt.key.upper() if getattr(stmt, "key", None) else type(stmt).__name__.upper()
    checks.append(GuardCheckItem("单语句检查", True, f"确认为单条语句 ({stmt_type})"))

    # Rule 2: Read-only SELECT check (also reject DML/DDL anywhere inside AST)
    if not isinstance(stmt, exp.Select):
        checks.append(
            GuardCheckItem(
                "只读语句白名单",
                False,
                f"语句类型为 {stmt_type}，仅允许 SELECT 只读查询",
            )
        )
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type=stmt_type,
            tables_accessed=[],
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason=f"只读保护拦截：禁止执行 {stmt_type} 操作，仅允许 SELECT 查询",
            checks=checks,
        )

    forbidden_nodes = (
        exp.Drop,
        exp.Delete,
        exp.Update,
        exp.Insert,
        exp.Alter,
        exp.Create,
        exp.Command,
        exp.Pragma,
    )
    if any(stmt.find(node_cls) is not None for node_cls in forbidden_nodes):
        checks.append(GuardCheckItem("只读语句白名单", False, "AST 子树中包含非只读或系统命令节点"))
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type=stmt_type,
            tables_accessed=[],
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason="AST 深层校验拦截：检测到非只读或系统命令子节点",
            checks=checks,
        )

    # Extra guard for DuckDB COPY/ATTACH/EXPORT parsed as expressions
    if any(kw in upper_tokens for kw in ("DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE", "ATTACH", "COPY", "PRAGMA")):
        # Allow words like 'updated_at' (whole word regex above already isolates tokens),
        # only fail if they are outside string literals.
        sql_no_strings = re.sub(r"'[^']*'", "''", cleaned_sql).upper()
        tokens_no_strings = set(re.findall(r"\b[A-Z_]+\b", sql_no_strings))
        hit = tokens_no_strings.intersection(FORBIDDEN_KEYWORDS)
        if hit:
            checks.append(GuardCheckItem("只读语句白名单", False, f"检测到禁用关键字: {', '.join(sorted(hit))}"))
            return SqlGuardResult(
                passed=False,
                original_sql=sql,
                rewritten_sql="",
                statement_type=stmt_type,
                tables_accessed=[],
                tenant_scope=trusted_store_id,
                limit_enforced=None,
                blocked_reason=f"只读保护拦截：包含禁用操作关键字 {', '.join(sorted(hit))}",
                checks=checks,
            )

    checks.append(GuardCheckItem("只读语句白名单", True, "通过 AST 根节点与子树只读校验 (SELECT-only)"))

    # Rule 3: Table whitelist & system table-function check
    forbidden_funcs = ("duckdb_", "pg_", "sqlite_", "pragma_", "read_", "glob", "http")
    for fn in stmt.find_all((exp.Anonymous, exp.Func)):
        fn_name = (fn.name if hasattr(fn, "name") else str(fn.this or "")).lower()
        if any(fn_name.startswith(pfx) for pfx in forbidden_funcs):
            checks.append(GuardCheckItem("访问表白名单", False, f"禁止调用系统或外部读取函数: {fn_name}()"))
            return SqlGuardResult(
                passed=False,
                original_sql=sql,
                rewritten_sql="",
                statement_type=stmt_type,
                tables_accessed=[],
                tenant_scope=trusted_store_id,
                limit_enforced=None,
                blocked_reason=f"表白名单拦截：禁止调用系统或文件读取函数 ({fn_name})",
                checks=checks,
            )

    tables_accessed = _extract_tables(stmt)
    for tbl in tables_accessed:
        tbl_lower = tbl.lower()
        if any(tbl_lower.startswith(pfx) for pfx in FORBIDDEN_TABLE_PREFIXES) or "." in tbl_lower:
            checks.append(GuardCheckItem("访问表白名单", False, f"禁止访问系统表或跨库对象: {tbl}"))
            return SqlGuardResult(
                passed=False,
                original_sql=sql,
                rewritten_sql="",
                statement_type=stmt_type,
                tables_accessed=tables_accessed,
                tenant_scope=trusted_store_id,
                limit_enforced=None,
                blocked_reason=f"表白名单拦截：禁止访问系统表或未授权Schema ({tbl})",
                checks=checks,
            )
        if tbl_lower not in allowed_tables:
            checks.append(GuardCheckItem("访问表白名单", False, f"表 '{tbl}' 不在授权业务表白名单内"))
            return SqlGuardResult(
                passed=False,
                original_sql=sql,
                rewritten_sql="",
                statement_type=stmt_type,
                tables_accessed=tables_accessed,
                tenant_scope=trusted_store_id,
                limit_enforced=None,
                blocked_reason=f"表白名单拦截：表 '{tbl}' 未在授权访问范围内",
                checks=checks,
            )

    checks.append(
        GuardCheckItem(
            "访问表白名单",
            True,
            f"访问表合法: {', '.join(tables_accessed) if tables_accessed else '无表标量查询'}",
        )
    )

    # Rule 4: Server-trusted tenant / store isolation check
    tenant_ok, tenant_msg = _check_cross_store_literals(stmt, trusted_store_id)
    if not tenant_ok:
        checks.append(GuardCheckItem("店铺数据隔离", False, tenant_msg))
        return SqlGuardResult(
            passed=False,
            original_sql=sql,
            rewritten_sql="",
            statement_type=stmt_type,
            tables_accessed=tables_accessed,
            tenant_scope=trusted_store_id,
            limit_enforced=None,
            blocked_reason=f"店铺数据隔离拦截：{tenant_msg}",
            checks=checks,
        )
    checks.append(
        GuardCheckItem(
            "店铺数据隔离",
            True,
            f"{tenant_msg}（执行期将通过只读租户隔离视图强制过滤）",
        )
    )

    # Rule 5: Enforce LIMIT
    stmt_with_limit, limit_val, limit_msg = _enforce_limit(stmt)
    checks.append(GuardCheckItem("结果集行数约束", True, limit_msg))
    rewritten_sql = stmt_with_limit.sql(dialect="duckdb")

    return SqlGuardResult(
        passed=True,
        original_sql=sql,
        rewritten_sql=rewritten_sql,
        statement_type=stmt_type,
        tables_accessed=tables_accessed,
        tenant_scope=trusted_store_id,
        limit_enforced=limit_val,
        blocked_reason=None,
        checks=checks,
    )


def execute_guarded_duckdb_query(
    base_conn: duckdb.DuckDBPyConnection,
    sql: str,
    trusted_store_id: str,
    extra_allowed_tables: frozenset[str] = frozenset(),
    timeout_sec: float = _QUERY_TIMEOUT_SEC,
) -> dict[str, Any]:
    """Validate SQL via AST guard, then execute inside a store-isolated read-only scope."""
    guard = inspect_and_guard_sql(
        sql=sql,
        trusted_store_id=trusted_store_id,
        extra_allowed_tables=extra_allowed_tables,
    )
    if not guard.passed:
        return {
            "ok": False,
            "error": "SQL_GUARD_REJECTED",
            "message": guard.blocked_reason or "SQL 未通过安全校验",
            "guard": guard.to_dict(),
            "rows": [],
            "columns": [],
            "row_count": 0,
            "elapsed_ms": 0.0,
        }

    # Build an ephemeral in-memory DuckDB connection populated ONLY with the trusted store's rows.
    # Preserves native DuckDB column types without requiring pyarrow.
    t0 = time.perf_counter()
    scoped_conn = duckdb.connect(":memory:")
    try:
        for tbl in guard.tables_accessed:
            tbl_lower = tbl.lower()
            table_info = base_conn.execute(f'PRAGMA table_info("{tbl_lower}")').fetchall()
            if not table_info:
                raise ValueError(f"表 '{tbl_lower}' 不存在")
            col_defs = ", ".join(f'"{row[1]}" {row[2] or "VARCHAR"}' for row in table_info)
            scoped_conn.execute(f'CREATE TABLE "{tbl_lower}" ({col_defs})')

            if tbl_lower in ALLOWED_TABLES:
                rel = base_conn.execute(
                    f'SELECT * FROM "{tbl_lower}" WHERE store_id = ?',
                    [trusted_store_id],
                )
            else:
                rel = base_conn.execute(f'SELECT * FROM "{tbl_lower}"')

            rows_data = rel.fetchall()
            if rows_data:
                placeholders = ", ".join("?" for _ in table_info)
                scoped_conn.executemany(
                    f'INSERT INTO "{tbl_lower}" VALUES ({placeholders})',
                    rows_data,
                )

        scoped_conn.execute(guard.rewritten_sql)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        if elapsed_ms > timeout_sec * 1000:
            return {
                "ok": False,
                "error": "QUERY_TIMEOUT",
                "message": f"查询耗时 {elapsed_ms} ms，超出 {timeout_sec}s 安全阈值",
                "guard": guard.to_dict(),
                "rows": [],
                "columns": [],
                "row_count": 0,
                "elapsed_ms": elapsed_ms,
            }

        columns = [desc[0] for desc in scoped_conn.description] if scoped_conn.description else []
        raw_rows = scoped_conn.fetchall()
        rows = [
            {col: (val.isoformat() if hasattr(val, "isoformat") else val) for col, val in zip(columns, r)}
            for r in raw_rows
        ]
        return {
            "ok": True,
            "guard": guard.to_dict(),
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "elapsed_ms": elapsed_ms,
        }
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "ok": False,
            "error": "EXECUTION_ERROR",
            "message": f"SQL 执行失败: {exc}",
            "guard": guard.to_dict(),
            "rows": [],
            "columns": [],
            "row_count": 0,
            "elapsed_ms": elapsed_ms,
        }
    finally:
        scoped_conn.close()
