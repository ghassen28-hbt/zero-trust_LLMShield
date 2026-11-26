"""Conservative AST validation; never executes a query."""

from time import perf_counter

import sqlglot
from sqlglot import exp
from sqlglot.errors import ErrorLevel

from llmshield.models import Decision, Status, make_decision
from llmshield.policy import Policy


BLOCKED = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
           exp.Command, exp.Merge, exp.Copy, exp.Transaction, exp.Into, exp.Anonymous)

ALLOWED_NODES = {"select", "from", "table", "identifier", "column", "alias", "tablealias",
                 "where", "eq", "neq", "gt", "gte", "lt", "lte", "and", "or", "not",
                 "paren", "literal", "boolean", "null", "is", "in", "between", "like",
                 "ilike", "order", "ordered", "limit", "offset", "distinct"}


def guard_sql(query: str, policy: Policy) -> Decision:
    started = perf_counter()
    def deny(reason: str, rule: str) -> Decision:
        return make_decision("sql", Status.DENY, reason, rule, query, started)
    if len(query) > policy.max_sql_length:
        return deny("SQL exceeds length limit", "sql.max_length")
    try:
        statements = sqlglot.parse(query, read="postgres", error_level=ErrorLevel.RAISE)
    except (sqlglot.errors.SqlglotError, ValueError, RecursionError):
        return deny("SQL parse failed", "sql.syntax")
    if len(statements) != 1 or statements[0] is None or not isinstance(statements[0], exp.Select):
        return deny("Only one read-only SELECT is allowed", "sql.statement")
    tree = statements[0]
    nodes = list(tree.walk())
    if any(node.key not in ALLOWED_NODES for node in nodes):
        return deny("Unsupported SQL expression", "sql.ast_allowlist")
    if any(table.db or table.catalog for table in tree.find_all(exp.Table)):
        return deny("Qualified table names are not allowed", "sql.schema")
    if len(nodes) > policy.max_sql_nodes:
        return deny("SQL complexity limit exceeded", "sql.max_nodes")
    if any(isinstance(node, BLOCKED) for node in nodes):
        return deny("Prohibited SQL operation", "sql.prohibited_ast")
    if any(isinstance(node, exp.Func) for node in nodes):
        return deny("Functions are not allowed", "sql.no_functions")
    def identifier_name(node: exp.Expression) -> str:
        identifier = node.this
        return node.name if isinstance(identifier, exp.Identifier) and identifier.args.get("quoted") else node.name.lower()

    tables = {identifier_name(node) for node in tree.find_all(exp.Table)}
    columns = {identifier_name(node) for node in tree.find_all(exp.Column)}
    if not tables or not policy.sql_tables or not tables <= policy.sql_tables:
        return deny("Table is not allowlisted", "sql.tables")
    if not policy.sql_columns or not columns <= policy.sql_columns:
        return deny("Column is not allowlisted", "sql.columns")
    if any(isinstance(node, (exp.Star, exp.Subquery, exp.Union, exp.Join)) for node in nodes):
        return deny("Wildcard, join or nested query is not allowed", "sql.shape")
    return make_decision("sql", Status.ALLOW, "Read-only query accepted", "sql.allowlist", query, started,
                         metadata={"tables": len(tables), "columns": len(columns), "ast_nodes": len(nodes)})
