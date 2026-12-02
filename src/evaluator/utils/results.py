'''
=======================================
EValuator: RESULTS DISCOVERY, LOADING AND COLLATION
=======================================
Reads `analyse` and `model` results from a file or a directory of per-tomogram files, and writes the combined export.
'''

# ====================
# Import external dependencies
# ====================
import pandas as pd
from pathlib import Path
from typing import Literal

# ====================
# Import internal EValuator objects
# ====================
from evaluator.utils import io as ioutil
from evaluator.utils.stems import tomo_stem

# ====================
# Define constants
# ====================
# Command: commands that write per-tomogram results
Command = Literal['analyse', 'model']

# SIZE_COL: fitted-sphere diameter from `model`, the size axis whenever model output is supplied
SIZE_COL = 'model_diameter_nm'

# _SUFFIXES: results file formats
_SUFFIXES: tuple[str, ...] = ('.json', '.csv')

# _FALLBACKS: files read when a directory holds no per-tomogram files (the collated export, then names written before per-tomogram analyse output)
_FALLBACKS: dict[str, tuple[str, ...]] = {
    'analyse': ('analyse_results_all.json', 'analyse_results_all.csv', 'evaluator-analyse_results*.csv'),
    'model': ('model_results_all.json', 'model_results_all.csv', 'model_results.json', 'model_results.csv'),
}

# ====================
# Define naming functions
# ====================
# per_tomo_name: results file name (no extension) for a tomogram's labelled file stem
def per_tomo_name(file_stem: str, command: Command) -> str:
    return f'{file_stem}_{command}_results'

# collated_name: collated results file name (no extension)
def collated_name(command: Command) -> str:
    return f'{command}_results_all'

# ====================
# Define loading functions
# ====================
# normalise: add the derived columns consumers join on, leaving every stored column untouched
def normalise(df: pd.DataFrame, command: Command) -> pd.DataFrame:
    if command == 'model':
        if 'label_id' in df.columns:
            df = df.assign(label=df['label_id'])
        if 'source_file' in df.columns:
            df = df.assign(tomogram=df['source_file'].astype(str).map(lambda s: Path(s).name))
        if 'radius' in df.columns and SIZE_COL not in df.columns:
            df = df.assign(**{SIZE_COL: pd.to_numeric(df['radius'], errors='coerce') * 2})
    if 'tomogram' in df.columns:
        df = df.assign(stem=df['tomogram'].astype(str).map(tomo_stem))
    return df

# load_results: every row of a command's results in a file or directory as one frame, only one tomogram's rows when stem is given
def load_results(path: Path, command: Command, *, stem: str | None = None) -> pd.DataFrame:
    frames = [normalise(_read_frame(p, command), command) for p in _paths(path, command, stem)]
    frames = [f for f in frames if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if stem is not None and 'stem' in out.columns:
        out = out[out['stem'] == stem].reset_index(drop=True)
    return out

# find_results: tomogram stem to the results file holding it
def find_results(directory: Path, command: Command) -> dict[str, Path]:
    per_tomo = _per_tomo(directory, command)
    if per_tomo:
        return per_tomo
    fallback = _fallback(directory, command)
    if fallback is None:
        return {}
    df = load_results(fallback, command)
    return {s: fallback for s in df['stem'].unique()} if 'stem' in df.columns else {}

# ====================
# Define collation and joining functions
# ====================
# collate: write every per-tomogram results file in a directory into one combined file, returns its path or None when the directory holds none
def collate(directory: Path, command: Command, output_format: ioutil.OutputFormat) -> Path | None:
    per_tomo = _per_tomo(directory, command)
    if not per_tomo:
        return None
    records: list[dict] = []
    for stem in sorted(per_tomo):
        records.extend(ioutil.read_results(per_tomo[stem])[0])
    parameters = {'command': command, 'n_files': len(per_tomo), 'sources': [per_tomo[s].name for s in sorted(per_tomo)]}
    return ioutil.write_results(records, parameters, directory / collated_name(command), output_format).primary_path

# join_results: inner join of analyse and model frames on (stem, label), plus the unmatched row counts on each side
def join_results(analyse: pd.DataFrame, model: pd.DataFrame) -> tuple[pd.DataFrame, int, int]:
    joined = analyse.merge(model, on=['stem', 'label'], how='inner', suffixes=('', '_model'))
    return joined, len(analyse) - len(joined), len(model) - len(joined)

# attach_fitted_diameter: left-join the fitted diameter onto analyse by (stem, label), masking unreliable fits
def attach_fitted_diameter(analyse: pd.DataFrame, model: pd.DataFrame) -> pd.DataFrame:
    fitted = model[['stem', 'label', SIZE_COL]].copy()
    if 'reliability.is_reliable' in model.columns:
        fitted[SIZE_COL] = fitted[SIZE_COL].where(model['reliability.is_reliable'].fillna(False).astype(bool))
    return analyse.merge(fitted.drop_duplicates(['stem', 'label']), on=['stem', 'label'], how='left')

# ====================
# Define private helpers
# ====================
# _per_tomo: tomogram stem to its newest per-tomogram results file in a directory, so a rerun in another format supersedes the old file
def _per_tomo(directory: Path, command: Command) -> dict[str, Path]:
    ending = f'_{command}_results'
    found: dict[str, Path] = {}
    for suffix in _SUFFIXES:
        for path in directory.glob(f'*{ending}{suffix}'):
            stem = tomo_stem(path.name[:-len(ending + suffix)])
            if stem not in found or path.stat().st_mtime > found[stem].stat().st_mtime:
                found[stem] = path
    return found

# _fallback: newest combined results file in a directory, or None
def _fallback(directory: Path, command: Command) -> Path | None:
    candidates = [p for pattern in _FALLBACKS[command] for p in directory.glob(pattern)]
    return max(candidates, key=lambda p: p.stat().st_mtime, default=None)

# _paths: the results files to read for a path, a directory holding no results raises
def _paths(path: Path, command: Command, stem: str | None) -> list[Path]:
    if path.is_file():
        return [path]
    per_tomo = _per_tomo(path, command)
    if per_tomo:
        if stem is not None:
            return [per_tomo[stem]] if stem in per_tomo else []
        return [per_tomo[s] for s in sorted(per_tomo)]
    fallback = _fallback(path, command)
    if fallback is None:
        raise FileNotFoundError(f'no {command} results found in {path!r}')
    return [fallback]

# _read_frame: one results file as a flat frame
def _read_frame(path: Path, command: Command) -> pd.DataFrame:
    # analyse csv is a flat table, and pandas keeps its booleans and NaN
    if command == 'analyse' and path.suffix == '.csv':
        return pd.read_csv(path)
    records, _ = ioutil.read_results(path)
    return pd.json_normalize(records)
