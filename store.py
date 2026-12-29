"""Atomic, deduplicated JSON/JSONL calibration storage (pure stdlib)."""

import json
import os
import time
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from models import ModelParams, Observation

DEFAULT_DATA_DIR = Path(os.environ.get("CC_DATA_DIR") or (Path(__file__).resolve().parent / "data"))


def _safe_replace(src: Path, dst: Path, retries: int = 8) -> None:
    for attempt in range(retries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt + 1 >= retries:
                raise
            time.sleep(0.15 * (1.5 ** attempt))


def observations_path(data_dir: Optional[Path] = None) -> Path:
    return (Path(data_dir) if data_dir else DEFAULT_DATA_DIR) / "observations.jsonl"


def model_path(data_dir: Optional[Path] = None) -> Path:
    return (Path(data_dir) if data_dir else DEFAULT_DATA_DIR) / "model_params.json"


def load_observations(data_dir: Optional[Path] = None) -> List[Observation]:
    path = observations_path(data_dir)
    if not path.exists():
        return []
    items: List[Observation] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        raw = json.loads(line)
        items.append(Observation(**raw))
    return items


def save_observations(observations: Iterable[Observation], data_dir: Optional[Path] = None) -> Path:
    path = observations_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.jsonl")
    lines = [json.dumps(o.to_dict(), ensure_ascii=False) for o in observations]
    tmp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    _safe_replace(tmp, path)
    return path


def append_observations(
    new_obs: Iterable[Observation],
    data_dir: Optional[Path] = None,
) -> Tuple[int, int]:
    """Append observations deduplicated by obs_id. Returns (added, skipped_duplicates)."""
    existing = load_observations(data_dir)
    seen = {o.obs_id for o in existing}
    added = 0
    skipped = 0
    for o in new_obs:
        if o.obs_id in seen:
            skipped += 1
            continue
        seen.add(o.obs_id)
        existing.append(o)
        added += 1
    if added > 0:
        save_observations(existing, data_dir)
    return added, skipped


def load_model(data_dir: Optional[Path] = None) -> ModelParams:
    path = model_path(data_dir)
    if not path.exists():
        return ModelParams()
    data = json.loads(path.read_text(encoding="utf-8"))
    return ModelParams.from_dict(data)


def save_model(model: ModelParams, data_dir: Optional[Path] = None) -> Path:
    path = model_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp.json")
    tmp.write_text(json.dumps(model.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    _safe_replace(tmp, path)
    return path


def reset_store(data_dir: Optional[Path] = None) -> None:
    for p in (observations_path(data_dir), model_path(data_dir)):
        if p.exists():
            p.unlink()
