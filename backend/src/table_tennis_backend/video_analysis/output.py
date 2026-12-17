"""分析成果物を保存する。"""

from pathlib import Path

from pydantic import BaseModel


def write_json(path: str | Path, model: BaseModel) -> str:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    temporary.write_text(model.model_dump_json(indent=2), encoding="utf-8")
    temporary.replace(destination)
    return str(destination)
