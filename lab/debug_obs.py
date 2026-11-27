"""Reproduce the OpenAPI schema generation crash."""
import llmshield.api as api_mod

app = api_mod.create_app(audit_path="/tmp/debug-openapi.db")
try:
    schema = app.openapi()
    print("SCHEMA OK, paths:", sorted(schema.get("paths", {}).keys()))
except Exception:
    import traceback
    print("SCHEMA GENERATION FAILED:")
    traceback.print_exc()
