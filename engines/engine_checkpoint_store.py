"""Safe publication for engines that expose a direct save method.

Stage content is validated by the existing checkpoint validators. This boundary
checks identity and filesystem placement, and never repairs or replaces a file.
Like the rest of local storage, parent directories must be trusted: a path check
is not a sandbox against another user concurrently replacing directories.
"""

from pathlib import Path
import re

from engines.verification_checkpoint import CheckpointInspector
from engines.verification_checkpoint_writer import AtomicCheckpointWriter
from engines.verification_pipeline_models import PipelineStage


def save_engine_checkpoint(
    report: dict, stage: PipelineStage, storage_dir: Path,
) -> Path:
    if not isinstance(report, dict):
        raise TypeError("Checkpoint payload must be a dict")
    research_id = report.get("research_id")
    if not isinstance(research_id, str) or re.fullmatch(r"[a-f0-9]{32}", research_id) is None:
        raise ValueError("Invalid research ID")
    stage = PipelineStage(stage)
    root = Path(storage_dir).absolute()
    inspector = CheckpointInspector(storage_dir=root)
    path = inspector.get_checkpoint_path(
        research_id, stage, report.get("batch_id"),
    )
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    if root.resolve() != root or path.parent.resolve() != path.parent:
        raise ValueError("Checkpoint storage must not contain symlinks")
    return AtomicCheckpointWriter.write(path, report)