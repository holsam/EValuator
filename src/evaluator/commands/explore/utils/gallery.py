'''
=======================================
EValuator: EXPLORE GALLERY SCANNING UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import os
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# ====================
# Import EValuator utilities
# ====================
from evaluator.utils import mrc as mrcutil
from evaluator.utils import results as resultsutil
from evaluator.utils.stems import tomo_stem

# ====================
# Pipeline stages
# ====================
STAGES = ('raw', 'segmentations', 'labelled', 'model', 'analyse')

# ====================
# Define dataclasses
# ====================
@dataclass
class ResultSet:
    '''
    One tomogram's processed output, resolved across stage directories
    '''
    stem: str
    labelled_mrc: Path | None
    fitted_mrc: Path | None
    raw_mrc: Path | None
    binary_mrc: Path | None
    analyse_csv: Path | None
    model_results_path: Path | None
    n_vesicles: int
    n_reliable: int | None
    evaluator_dir: Path | None = None

# ====================
# Define helper functions
# ====================
def _load_frame(directory: Path | None, command: str) -> pd.DataFrame:
    '''
    Returns a stage directory's results as one frame, empty when the directory is missing or holds none
    '''
    if directory is None or not directory.is_dir():
        return pd.DataFrame()
    try:
        return resultsutil.load_results(directory, command)
    except FileNotFoundError:
        return pd.DataFrame()

def _count_labels(labelled_mrc: Path) -> int:
    '''
    Returns the number of distinct non-zero label ids in a labelled MRC.

    Reads the mmap slab by slab and unions per-slice uniques so the whole
    volume is never materialised in memory at once (the old np.asarray(f.data)
    copy was the scan bottleneck for large tomograms).
    '''
    import mrcfile

    seen: set[int] = set()
    with mrcfile.mmap(str(labelled_mrc), mode='r', permissive=True) as f:
        data = f.data
        if data is None:
            return 0
        if data.ndim < 3:
            seen.update(int(v) for v in np.unique(data))
        else:
            for z in range(data.shape[0]):
                seen.update(int(v) for v in np.unique(data[z]))
    seen.discard(0)
    return len(seen)

def _count_labels_worker(item: tuple[str, str]) -> tuple[str, int]:
    '''
    Pool worker: (stem, path) -> (stem, label count). Never raises.
    '''
    stem, path = item
    try:
        return stem, _count_labels(Path(path))
    except Exception:
        return stem, 0

def _names_in_dir(directory: Path | None, patterns: tuple[str, ...] = mrcutil.MRC_PATTERNS) -> frozenset[str]:
    '''
    Returns the set of filenames matching any pattern in a directory, or an empty set if the directory is missing
    '''
    if directory is None or not directory.is_dir():
        return frozenset()
    return frozenset(p.name for pattern in patterns for p in directory.glob(pattern))

def _stem_map(names: frozenset[str]) -> dict[str, str]:
    '''
    Maps each file's canonical tomogram stem to its filename (last write wins)
    '''
    return {tomo_stem(name): name for name in names}

def _pick(directory: Path | None, names: frozenset[str], *candidates: str, glob_fallback: str | None = None) -> Path | None:
    '''
    Returns directory / first candidate filename present in names, else None
    '''
    if directory is None:
        return None
    exact = next((directory / c for c in candidates if c in names), None)
    if exact is not None or glob_fallback is None:
        return exact
    return next(iter(sorted(directory.glob(glob_fallback))), None)

# ====================
# Default stage directories
# ====================
def default_stage_dirs(root: Path) -> dict[str, Path | None]:
    '''
    Guess each stage directory from common subfolder names under root
    '''
    candidates = {
        'raw': ('raw', 'raw_tomograms', 'tomograms'),
        'segmentations': ('segmentations', 'segmented', 'segment', 'seg'),
        'labelled': ('labelled', 'evaluator/label', 'label'),
        'model': ('model', 'evaluator/model'),
        'analyse': ('analyse', 'evaluator/analyse', 'analysis'),
    }
    return {
        stage: next((root / name for name in names if (root / name).is_dir()), None)
        for stage, names in candidates.items()
    }


# ====================
# Define scan function
# ====================
ProgressFn = Callable[..., None]

def scan_stage_dirs(
    stage_dirs: dict[str, Path | None],
    progress: ProgressFn | None = None,
) -> list[ResultSet]:
    '''
    Scan stage directories and return one ResultSet per stem.

    progress(key, message, current=None, total=None) is called at each step so
    the caller can surface a verbose status; label counting for volumes with no
    cheaper vesicle count is done in parallel.
    '''
    _emit: ProgressFn = progress or (lambda *a, **k: None)

    raw_d = stage_dirs.get('raw')
    seg_d = stage_dirs.get('segmentations')
    lab_d = stage_dirs.get('labelled')
    mod_d = stage_dirs.get('model')
    ana_d = stage_dirs.get('analyse')

    # Model and analyse results: one frame each, plus the file each stem came from so the tomogram page can load just that stem
    _emit('model', 'Reading model results files...')
    model_df = _load_frame(mod_d, 'model')
    model_paths = resultsutil.find_results(mod_d, 'model') if mod_d and mod_d.is_dir() else {}
    n_fitted: dict[str, int] = model_df['stem'].value_counts().to_dict() if 'stem' in model_df.columns else {}
    n_reliable_by_stem: dict[str, int] = (
        model_df['reliability.is_reliable'].fillna(False).astype(bool).groupby(model_df['stem']).sum().astype(int).to_dict()
        if 'reliability.is_reliable' in model_df.columns else {}
    )
    _emit('model', f'Model results: {len(n_fitted)} stems with records')

    _emit('analyse', 'Reading analyse results...')
    analyse_df = _load_frame(ana_d, 'analyse')
    analyse_paths = resultsutil.find_results(ana_d, 'analyse') if ana_d and ana_d.is_dir() else {}
    analyse_counts: dict[str, int] = analyse_df['stem'].value_counts().to_dict() if 'stem' in analyse_df.columns else {}
    _emit('analyse', f'Analyse results: {len(analyse_counts)} stems with rows')

    # List each directory once; resolve per-stem paths by membership
    _emit('list', 'Listing stage directories...')
    raw_names = _names_in_dir(raw_d)
    seg_names = _names_in_dir(seg_d)
    lab_names = _names_in_dir(lab_d)
    mod_names = _names_in_dir(mod_d)

    # Canonical stem -> actual filename for each stage that names files per tomogram
    raw_map = _stem_map(raw_names)
    seg_map = _stem_map(seg_names)
    lab_map = _stem_map(lab_names)

    stems = sorted(
        set(raw_map)
        | set(seg_map)
        | set(lab_map)
        | {tomo_stem(name) for name in mod_names}
        | set(n_fitted),
    )
    _emit('resolve', f'Resolving paths for {len(stems)} stems...', 0, len(stems))

    # First pass: resolve paths and any count we can get without reading a volume
    partials: list[dict] = []
    need_count: list[tuple[str, str]] = []  # (stem, labelled_mrc path) for parallel counting
    for i, stem in enumerate(stems):
        raw_mrc = (raw_d / raw_map[stem]) if stem in raw_map else None
        binary_mrc = (seg_d / seg_map[stem]) if stem in seg_map else None
        labelled_mrc = (lab_d / lab_map[stem]) if stem in lab_map else None
        fitted_mrc = _pick(
            mod_d, mod_names,
            f'{stem}_labelled_model_fitted.mrc', f'{stem}_model_fitted.mrc',
            f'{stem}_fitted.mrc', 'model_fitted.mrc',
            glob_fallback=f'{stem}*fitted*.mrc',
        )
        analyse_csv = analyse_paths.get(stem)

        has_model_output = stem in n_fitted and fitted_mrc is not None
        n_reliable = n_reliable_by_stem.get(stem, 0) if stem in n_fitted else None

        n_vesicles: int | None
        if stem in n_fitted:
            n_vesicles = n_fitted[stem]
        elif stem in analyse_counts:
            n_vesicles = analyse_counts[stem]
        elif labelled_mrc is not None and labelled_mrc.exists():
            n_vesicles = None  # filled in by the parallel label count below
            need_count.append((stem, str(labelled_mrc)))
        else:
            n_vesicles = 0

        partials.append({
            'stem': stem,
            'labelled_mrc': labelled_mrc,
            'fitted_mrc': fitted_mrc if has_model_output else None,
            'raw_mrc': raw_mrc,
            'binary_mrc': binary_mrc,
            'analyse_csv': analyse_csv,
            'model_results_path': model_paths.get(stem) if has_model_output else None,
            'n_vesicles': n_vesicles,
            'n_reliable': n_reliable,
        })
        if (i + 1) % 200 == 0 or i + 1 == len(stems):
            _emit('resolve', f'Resolved {i + 1}/{len(stems)} stems...', i + 1, len(stems))

    # Second pass: count labels for the remaining volumes in parallel
    counts: dict[str, int] = {}
    total = len(need_count)
    if total:
        workers = min(total, max(1, (os.cpu_count() or 2)))
        _emit('count', f'Counting labels in {total} volume(s) using {workers} worker(s)...', 0, total)
        done = 0
        try:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                for stem, count in pool.map(_count_labels_worker, need_count, chunksize=4):
                    counts[stem] = count
                    done += 1
                    if done % 25 == 0 or done == total:
                        _emit('count', f'Counted labels in {done}/{total} volume(s)...', done, total)
        except Exception as exc:  # pool unavailable -> fall back to sequential
            _emit('count', f'Parallel count unavailable ({exc}); counting sequentially...', done, total)
            for stem, path in need_count:
                if stem in counts:
                    continue
                counts[stem] = _count_labels_worker((stem, path))[1]
                done += 1
                if done % 25 == 0 or done == total:
                    _emit('count', f'Counted labels in {done}/{total} volume(s)...', done, total)

    result_sets = [
        ResultSet(
            stem=p['stem'],
            labelled_mrc=p['labelled_mrc'],
            fitted_mrc=p['fitted_mrc'],
            raw_mrc=p['raw_mrc'],
            binary_mrc=p['binary_mrc'],
            analyse_csv=p['analyse_csv'],
            model_results_path=p['model_results_path'],
            n_vesicles=p['n_vesicles'] if p['n_vesicles'] is not None else counts.get(p['stem'], 0),
            n_reliable=p['n_reliable'],
        )
        for p in partials
    ]
    _emit('done', f'{len(result_sets)} results resolved')
    return result_sets

# ====================
# Mid-slice 2D preview (thumbnail gallery)
# ====================
def midslice_preview(path: Path, is_label: bool = False) -> np.ndarray:
    '''
    Return the central Z slice of an MRC as a uint8 greyscale image, using mmap so only one slice read instead of volume
    is_label: normalise by max (label ids) instead of a 1-99 percentile stretch
    '''
    import mrcfile

    with mrcfile.mmap(str(path), mode='r', permissive=True) as f:
        z = f.data.shape[0] // 2
        sl = np.asarray(f.data[z], dtype=np.float32)

    if is_label:
        top = sl.max()
        img = sl / top if top > 0 else sl
    else:
        lo, hi = np.percentile(sl, [1, 99])
        img = np.clip((sl - lo) / (hi - lo + 1e-9), 0, 1)
    return (img * 255).astype(np.uint8)
