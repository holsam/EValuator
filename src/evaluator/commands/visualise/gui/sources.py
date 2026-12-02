'''
EValuator: finds the files for each analysed tomogram under a source directory
'''

# Import external dependencies
import re
from dataclasses import dataclass
from pathlib import Path
import pandas

# Import internal EValuator objects
from evaluator.utils import mrc as mrcutil

# LABELLED_SUFFIX: label writes <segmentation>_labelled.mrc, or _labelled-N when that name is taken
LABELLED_SUFFIX: re.Pattern[str] = re.compile(r'_labelled(-\d+)?$')

# MRC_PATTERNS: tomogram and labelled file patterns
MRC_PATTERNS: tuple[str, ...] = ('*.mrc', '*.mrc.gz')

# MRC_SUFFIXES: suffixes tried when looking for an unlabelled tomogram by stem
MRC_SUFFIXES: tuple[str, ...] = ('.mrc', '.mrc.gz')

# Source: one analysed tomogram and the files found for it
@dataclass(frozen=True)
class Source:
    # 'tomogram' value in the analyse csv, which is the labelled file name
    name: str
    # None when no file of that name is under the source directory
    labelled: Path | None
    # None when the unlabelled tomogram it was made from is not under the source directory
    tomogram: Path | None

# _index_mrc: first MRC file under root for each file name, empty when no directory is chosen
def _index_mrc(root: Path | None) -> dict[str, Path]:
    index: dict[str, Path] = {}
    if root is None:
        return index
    for pattern in MRC_PATTERNS:
        for path in sorted(root.rglob(pattern)):
            index.setdefault(path.name, path)
    return index

# _tomogram_stem: stem of the unlabelled tomogram a labelled file was made from, None if the name has no labelled suffix
def _tomogram_stem(labelled_name: str) -> str | None:
    stem = mrcutil.mrc_stem(Path(labelled_name))
    base = LABELLED_SUFFIX.sub('', stem)
    return base if base != stem else None

# list_sources: one Source per tomogram in the analyse csv, in csv order, with files looked up under the chosen directories
def list_sources(csv: Path, labelled_dir: Path | None, tomogram_dir: Path | None) -> list[Source]:
    labelled_index = _index_mrc(labelled_dir)
    tomogram_index = _index_mrc(tomogram_dir)
    names = pandas.read_csv(csv, usecols=['tomogram'])['tomogram'].dropna().astype(str).unique()
    sources: list[Source] = []
    for name in names:
        base = _tomogram_stem(name)
        tomogram = None
        if base is not None:
            tomogram = next((tomogram_index[base + suffix] for suffix in MRC_SUFFIXES if base + suffix in tomogram_index), None)
        sources.append(Source(name, labelled_index.get(name), tomogram))
    return sources
