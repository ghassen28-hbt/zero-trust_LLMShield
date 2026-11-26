"""Generate missing local credentials; never rotate or print existing secrets."""
from pathlib import Path
import secrets

folder = Path(__file__).resolve().parent / ".secrets"
folder.mkdir(exist_ok=True)
for name in ("service_token", "audit_token"):
    path = folder / name
    if not path.exists():
        with path.open("x", encoding="ascii") as output:
            output.write(secrets.token_hex(48))
        path.chmod(0o600)
    print(f"Credential ready: {path.name}")
