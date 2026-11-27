"""Local interactive-CLI settings. Conversation contents are never saved here."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

DEFAULT_PATH = Path.home() / ".config" / "claims-bi-agent" / "preferences.json"


def load_currency(path: Path) -> bool:
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return False
    except ValueError as exc:
        raise ValueError("Preferences must contain a JSON object.") from exc
    if not isinstance(saved, dict) or saved.get("currency") not in (None, "SGD"):
        raise ValueError("Supported currency preferences are SGD and default.")
    return saved.get("currency") == "SGD"


def save_currency(path: Path, sgd_only: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump({"currency": "SGD" if sgd_only else None}, output)
            output.write("\n")
            output.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
