import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def generate_synthetic(out_dir: Path) -> Path:
    """Run scripts/generate_synthetic_resumes.py into out_dir."""
    spec = importlib.util.spec_from_file_location("gen_resumes", ROOT / "scripts" / "generate_synthetic_resumes.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.OUT = out_dir
    mod.main()
    return out_dir
