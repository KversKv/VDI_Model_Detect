import csv
import json
from datetime import datetime
from pathlib import Path

from version import __version__
from vdi_model_detect.core.probe import (
    CAPABILITY_LABELS,
    CAPABILITY_ORDER,
    ModelProbeResult,
)


def export_results(
    file_path: str | Path,
    base_url: str,
    results: list[ModelProbeResult],
) -> None:
    path = Path(file_path)
    if path.suffix.lower() == ".csv":
        _export_csv(path, results)
    else:
        _export_json(path, base_url, results)


def _export_json(
    path: Path, base_url: str, results: list[ModelProbeResult]
) -> None:
    payload = {
        "application": "VDI Model Detect",
        "version": __version__,
        "exported_at": datetime.now().astimezone().isoformat(),
        "base_url": base_url,
        "capability_labels": CAPABILITY_LABELS,
        "results": [result.to_dict() for result in results],
    }
    with path.open("w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)


def _export_csv(path: Path, results: list[ModelProbeResult]) -> None:
    fieldnames = ["模型 ID", "提供方", "总耗时(ms)"]
    for name in CAPABILITY_ORDER:
        label = CAPABILITY_LABELS[name]
        fieldnames.extend([f"{label}-状态", f"{label}-耗时(ms)", f"{label}-详情"])
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            row: dict[str, object] = {
                "模型 ID": result.model.id,
                "提供方": result.model.owned_by,
                "总耗时(ms)": result.elapsed_ms,
            }
            for name in CAPABILITY_ORDER:
                label = CAPABILITY_LABELS[name]
                capability = result.capabilities[name]
                row[f"{label}-状态"] = capability.state.value
                row[f"{label}-耗时(ms)"] = capability.latency_ms
                row[f"{label}-详情"] = capability.detail
            writer.writerow(row)
