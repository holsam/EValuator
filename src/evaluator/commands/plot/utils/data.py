'''
=======================================
EValuator: PLOT DATA PREPROCESSING
=======================================
'''

# ====================
# Import external dependencies
# ====================
import pandas as pd
from pathlib import Path

# ====================
# Import internal EValuator utilities
# ====================
from evaluator.utils import results as resultsutil
from evaluator.utils.settings import lg

# ====================
# Define constant variables
# ====================
ANALYSE_REQUIRED = ['tomogram', 'label', 'equiv_diameter_nm', 'major_axis_diameter', 'minor_axis_diameter', 'aspect_ratio', 'eccentricity', 'membrane_volume', 'lumen_volume', 'surface_area', 'is_enclosed', 'closure_fill_ratio']
MODEL_REQUIRED = ['label_id', 'source_file', 'chosen_model', 'radius', 'rmse_nm']
# SIZE_COL: fitted-sphere diameter from `model`, used as the size axis whenever model output is supplied
SIZE_COL = resultsutil.SIZE_COL

# ====================
# Define loaders
# ====================
def load_analyse(path: Path, *, include_flagged: bool = False) -> pd.DataFrame:
    df = resultsutil.load_results(path, 'analyse')
    _validate(df, ANALYSE_REQUIRED, path.name)
    if include_flagged or 'is_vesicle_like' not in df.columns:  # older csvs predate the column: nothing to filter
        return df
    keep = df['is_vesicle_like'].fillna(False).astype(bool)
    dropped = df[~keep]
    if len(dropped):
        lg.info(f'plot | {path.name}: excluded {len(dropped)}/{len(df)} component(s) flagged as not vesicle-like (is_vesicle_like == False)')
        _log_drop_reasons(dropped)
    return df[keep].reset_index(drop=True)

def load_model(path: Path) -> pd.DataFrame:
    df = resultsutil.load_results(path, 'model')  # flat columns ('reliability.is_reliable' etc.) and SIZE_COL come from load_results
    _validate(df, MODEL_REQUIRED, path.name)
    return df

# aggregate_tomograms: one row per tomogram holding the median of each feature and the EV count, so tomograms (not EVs) are the unit of analysis
def aggregate_tomograms(df: pd.DataFrame, feats: list[str], keys: tuple[str, ...] = ('group', 'sample_id', 'tomogram')) -> pd.DataFrame:
    keys = [k for k in keys if k in df.columns]
    num = df[keys].join(df[feats].apply(pd.to_numeric, errors='coerce'))
    grouped = num.groupby(keys, dropna=False)
    out = grouped[feats].median()
    out.insert(0, 'n_evs', grouped.size())
    return out.reset_index()

# tomogram_note: caveat text for statistics computed on per-tomogram medians
def tomogram_note(tomo: pd.DataFrame) -> str:
    n_samples = tomo['sample_id'].nunique() if 'sample_id' in tomo.columns else 1
    return (f'n = {len(tomo)} tomogram(s) from {n_samples} sample(s); each tomogram contributes its median, so EVs are not treated as independent. ')

# populations: named subsets of the unfiltered analyse frame, for reporting the QC filter and z clipping both ways
def populations(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    out = {'all': df}
    if 'is_vesicle_like' not in df.columns:
        return out
    keep = df['is_vesicle_like'].fillna(False).astype(bool)
    out['vesicle_like'] = df[keep]
    if 'touches_z_boundary' in df.columns:
        clipped = df['touches_z_boundary'].fillna(False).astype(bool)
        out['vesicle_like_no_z_clip'] = df[keep & ~clipped]
    return out

# pooling_note: caveat text for any statistic that treats pooled EVs as independent observations
def pooling_note(df: pd.DataFrame, n_samples: int = 1) -> str:
    return (f'n = {len(df)} EVs pooled across {df["tomogram"].nunique()} tomogram(s) and {n_samples} sample(s); EVs are treated as independent and no clustering-adjusted test is applied, so treat statistics as descriptive only')

# ====================
# Define private helpers
# ====================
def _validate(df: pd.DataFrame, required: list[str], name: str) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise ValueError(f'{name}: input missing required column(s): {", ".join(missing)}')

def _log_drop_reasons(dropped: pd.DataFrame) -> None:
    if 'qc_flags' not in dropped.columns:
        return
    # qc_flags is comma-separated, so a component with two flags counts once under each
    flags = dropped['qc_flags'].dropna().astype(str).str.split(',').explode().str.strip()
    counts = flags[flags != ''].value_counts()
    if not counts.empty:
        lg.info('plot |   by reason: ' + ', '.join(f'{reason}={n}' for reason, n in counts.items()))
