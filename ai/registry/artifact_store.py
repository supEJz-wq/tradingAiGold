from pathlib import Path
from typing import Any

import joblib


def save_model_bundle(
    storage_root: Path,
    model_version: str,
    bundle: dict[str, Any],
) -> Path:
    """Persist a versioned model bundle via joblib under storage/models/."""
    target_dir = storage_root / model_version
    target_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = target_dir / "model.joblib"
    joblib.dump(bundle, artifact_path)
    return artifact_path


def load_model_bundle(artifact_path: Path | str) -> dict[str, Any]:
    """Load a persisted model bundle."""
    return joblib.load(artifact_path)

