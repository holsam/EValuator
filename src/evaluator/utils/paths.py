'''
=======================================
EValuator: OUTPUT PATH UTILITIES
=======================================
Functions for constructing and validating output directory structures
and generating unique output file names.
'''

# ====================
# Import external dependencies
# ====================
from pathlib import Path
from typing import Optional

# =========================
# DEFINE FUNCTION: generate_command_output_dir
# =========================
def generate_command_output_dir(evaluator_dir: Path, command: str) -> Path:
    out_dir = evaluator_dir / command
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir

# =========================
# DEFINE FUNCTION: unique_path
# =========================
def unique_path(directory: Path, stem: str, suffix: str) -> Path:
    '''
    First free path of the form <stem><suffix>, <stem>-1<suffix>, <stem>-2<suffix>, ... in directory.
    '''
    path = directory / f'{stem}{suffix}'
    counter = 1
    while path.exists():
        path = directory / f'{stem}-{counter}{suffix}'
        counter += 1
    return path

# =========================
# DEFINE FUNCTION: checkUniqueFileName
# =========================
def checkUniqueFileName(
    out_dir: Path,
    command: str,
    orig_name: Optional[str] = "",
    overlay_style: Optional[str] = "",
    fmt: Optional[str] = "",
    vis_out: Optional[str] = "",
) -> Path:
    '''
    Build a unique output file path for a given command, incrementing a counter
    suffix if a file with the same name already exists.

    Naming patterns by command:
        label    →<orig_name>_overlay-<overlay_style>.<fmt>
        overlay  → <orig_name>_overlay-<overlay_style>.<fmt>
        visualise→ <orig_name>_<vis_out>.<fmt>
        explore   → <orig_name>_filtered.csv
    '''
    naming_patterns = {
        "label": ''.join([orig_name, "_overlay-", overlay_style]),
        "overlay": ''.join([orig_name, "_overlay-", overlay_style]),
        "visualise": ''.join([orig_name, "_", vis_out]),
        "explore": ''.join([orig_name, "_filtered"])
    }
    out_fmt = {
        "label": ''.join([".", fmt]),
        "overlay": ''.join([".", fmt]),
        "visualise": ''.join([".", fmt]),
        "explore": ".csv"
    }
    return unique_path(out_dir, naming_patterns[command], out_fmt[command])