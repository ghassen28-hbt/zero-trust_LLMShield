"""Create the runtime database credential without exposing or rotating it."""
from pathlib import Path
import secrets

folder = Path(__file__).resolve().parents[1] / ".secrets"
folder.mkdir(exist_ok=True)
path = folder / "database_password"
if not path.exists():
    with path.open("x", encoding="ascii") as output:
        output.write(secrets.token_hex(48))
    path.chmod(0o600)
print("Runtime database credential ready")
