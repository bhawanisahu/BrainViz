import json
import logging
from pathlib import Path
from typing import Tuple, Dict, Any

import numpy as np

logger = logging.getLogger(__name__)


def _read_obj_vertices(obj_path: Path) -> np.ndarray:
    verts = []
    with open(obj_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.startswith("v "):
                parts = line.strip().split()
                if len(parts) >= 4:
                    try:
                        x, y, z = map(float, parts[1:4])
                        verts.append((x, y, z))
                    except Exception:
                        continue
    return np.asarray(verts, dtype=np.float32)


def validate_brain_mesh(obj_path: Path) -> Dict[str, Any]:
    """Lightweight QC for anatomical brain meshes.

    Returns a dict with metrics and pass/warn flags.
    Criteria (heuristic):
    - vertex_count in [50k, 600k]
    - bbox extent ranges roughly within human brain sizes in mm: x,y in [80, 200], z in [80, 240]
    - aspect ratios not extreme (max/min extent < 4.0)
    """
    metrics: Dict[str, Any] = {
        "exists": False,
        "vertex_count": 0,
        "bbox_min": None,
        "bbox_max": None,
        "extents": None,
        "passes": True,
        "warnings": [],
        "errors": [],
    }
    if not obj_path.exists():
        metrics["errors"].append("mesh not found")
        metrics["passes"] = False
        return metrics

    metrics["exists"] = True
    V = _read_obj_vertices(obj_path)
    n = int(V.shape[0])
    metrics["vertex_count"] = n
    if n == 0:
        metrics["errors"].append("no vertices parsed")
        metrics["passes"] = False
        return metrics

    vmin = V.min(axis=0)
    vmax = V.max(axis=0)
    ext = vmax - vmin
    metrics["bbox_min"] = vmin.tolist()
    metrics["bbox_max"] = vmax.tolist()
    metrics["extents"] = ext.tolist()

    # Heuristics
    if n < 50000:
        metrics["errors"].append("vertex_count too low (<50k) -> under-detailed or empty surface")
        metrics["passes"] = False
    if n > 600000:
        metrics["warnings"].append("vertex_count very high (>600k) -> may be noisy")

    if np.any(ext <= 10):  # clearly wrong scale
        metrics["errors"].append("bbox extents too small -> wrong units/scale")
        metrics["passes"] = False
    else:
        max_extent = float(ext.max())
        min_extent = float(ext.min())
        if min_extent > 0 and max_extent / min_extent > 4.0:
            metrics["errors"].append("extreme aspect ratio -> likely malformed mesh")
            metrics["passes"] = False

        # Soft bounds for brain dimensions in mm
        for i, axis in enumerate(["x", "y", "z"]):
            if ext[i] < 60 or ext[i] > 260:
                metrics["warnings"].append(f"{axis}-extent {ext[i]:.1f}mm unusual for brain")

    return metrics


def save_qc_report(obj_path: Path, qc: Dict[str, Any]) -> Path:
    out = obj_path.with_suffix(".qc.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(qc, f, indent=2)
    logger.info(f"Mesh QC saved: {out}")
    return out
