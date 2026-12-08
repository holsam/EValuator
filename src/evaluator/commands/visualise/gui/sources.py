'''
EValuator: finds the files for each analysed tomogram under a source directory
'''

# Import external dependencies
import re
from dataclasses import dataclass
from pathlib import Path

# Import internal EValuator objects
from evaluator.utils import mrc as mrcutil
from evaluator.utils import results as resultsutil

# LABELLED_SUFFIX: label writes <segmentation>_labelled.mrc, or _labelled-N when that name is taken
LABELLED_SUFFIX: re.Pattern[str] = re.compile(r'_labelled(-\d+)?$')

# MRC_PATTERNS: tomogram and labelled file patterns
MRC_PATTERNS: tuple[str, ...] = ('*.mrc', '*.mrc.gz')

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

# _tomogram_for: unlabelled tomogram a labelled name came from; the segmentation name adds parts after a '.' or '_' (e.g. .denoised_segmented), so the longest tomogram stem followed by one wins
def _tomogram_for(labelled_name: str, tomogram_index: dict[str, Path]) -> Path | None:
    stem = mrcutil.mrc_stem(Path(labelled_name))
    base = LABELLED_SUFFIX.sub('', stem)
    candidates = [(mrcutil.mrc_stem(path), path) for path in tomogram_index.values()]
    matches = [(t_stem, path) for t_stem, path in candidates if base == t_stem or (base.startswith(t_stem) and base[len(t_stem)] in '._')]
    return max(matches, key=lambda m: len(m[0]))[1] if matches else None

# list_sources: one Source per tomogram in the analyse csv, in csv order, with files looked up under the chosen directories
def list_sources(csv: Path, labelled_dir: Path | None, tomogram_dir: Path | None) -> list[Source]:
    labelled_index = _index_mrc(labelled_dir)
    tomogram_index = _index_mrc(tomogram_dir)
    table = resultsutil.load_results(csv, 'analyse')
    if 'tomogram' not in table.columns:
        raise ValueError(f'{csv.name!r} has no tomogram column')
    names = table['tomogram'].dropna().astype(str).unique()
    sources: list[Source] = []
    for name in names:
        sources.append(Source(name, labelled_index.get(name), _tomogram_for(name, tomogram_index)))
    return sources
