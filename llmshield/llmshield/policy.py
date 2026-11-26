"""Small, explicit policy with secure defaults."""

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    html_tags: frozenset[str] = frozenset({"p", "br", "h1", "h2", "h3", "h4", "ul", "ol", "li", "strong", "em", "b", "i", "blockquote", "code", "pre", "a"})
    html_attributes: dict[str, set[str]] = Field(default_factory=lambda: {"a": {"href", "title"}})
    url_schemes: frozenset[str] = frozenset({"http", "https"})
    url_ports: frozenset[int] = frozenset({80, 443})
    url_allow_hosts: frozenset[str] = frozenset()
    max_redirects: int = Field(default=2, ge=0, le=5)
    max_fetch_bytes: int = Field(default=262144, ge=1024, le=1048576)
    timeout_seconds: float = Field(default=5, gt=0, le=15)
    fetch_content_types: frozenset[str] = frozenset({"text/html", "text/plain", "application/xhtml+xml"})
    sql_tables: frozenset[str] = frozenset()
    sql_columns: frozenset[str] = frozenset()
    max_sql_nodes: int = Field(default=100, ge=1, le=1000)
    max_sql_length: int = Field(default=5000, ge=1, le=50000)

    @model_validator(mode="after")
    def validate_security_bounds(self) -> "Policy":
        safe_tags = {"p", "br", "h1", "h2", "h3", "h4", "ul", "ol", "li", "strong", "em", "b", "i", "blockquote", "code", "pre", "a"}
        if not self.html_tags <= safe_tags:
            raise ValueError("HTML policy contains unsupported tags")
        for tag, attributes in self.html_attributes.items():
            if tag not in safe_tags or not attributes <= ({"href", "title"} if tag == "a" else {"title"}):
                raise ValueError("HTML policy contains unsupported attributes")
        if not self.url_schemes or not self.url_schemes <= {"http", "https"}:
            raise ValueError("Only HTTP(S) schemes are supported")
        if not self.url_ports or any(port < 1 or port > 65535 for port in self.url_ports):
            raise ValueError("Invalid destination ports")
        if any(not host or host != host.lower().rstrip(".") or any(c in host for c in "/*:% ") for host in self.url_allow_hosts):
            raise ValueError("Laboratory exceptions require exact lowercase DNS hostnames")
        return self


DEFAULT_POLICY = Policy()
