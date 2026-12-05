'''
=======================================
EValuator: IO ANALYSIS UTILITIES
=======================================
'''
# ====================
# Import external dependencies
# ====================
import datetime, pandas
from pathlib import Path
from rich import print

# ====================
# Import shared EValuator utilities
# ====================
from evaluator.utils import io as ioutil
from evaluator.utils import mrc as mrcutil
from evaluator.utils import results as resultsutil
from evaluator.utils.settings import lg

# =========================
# DEFINE FUNCTION: saveResults
# =========================
def saveResults(analyse_results, out_dir: Path, output_format: ioutil.OutputFormat, parameters: dict):
    '''
    Write one results file per tomogram into out_dir and return every row as a pandas DataFrame.
    '''
    by_tomogram: dict[str, list[dict]] = {}
    for row in analyse_results:
        by_tomogram.setdefault(row['tomogram'], []).append(row)
    for tomogram, rows in by_tomogram.items():
        name = resultsutil.per_tomo_name(mrcutil.mrc_stem(Path(tomogram)), 'analyse')
        ioutil.write_results(rows, {**parameters, 'source_file': tomogram, 'n_components': len(rows)}, out_dir / name, output_format)
    lg.info(f"Analyse results for {len(by_tomogram)} tomogram(s) saved to: {out_dir}")
    return pandas.DataFrame(analyse_results)

# =========================
# DEFINE FUNCTION: printSummaryMessage
# =========================
def printSummaryMessage(results, nfiles: int, startt: datetime.datetime, endt: datetime.datetime, out_path: Path):
    RUNTIME = endt - startt
    print(f"\n[bold]Pipeline run summary[/bold]")
    print(f"- Runtime: {RUNTIME}")
    print(f"- Segmentation files processed: {nfiles}")
    print(f"- Segmentation files with EVs: {results['tomogram'].nunique()} ({(100 * results['tomogram'].nunique()) / nfiles:.1f}%)")
    print(f"- EVs processed: {len(results)}")
    print(f"- Number of enclosed EVs: {results['is_enclosed'].sum()} ({100 * results['is_enclosed'].mean():.1f}%)")
    if 'is_vesicle_like' in results:
        print(f"- Vesicle-like components: {results['is_vesicle_like'].sum()} / {len(results)} ({100 * results['is_vesicle_like'].mean():.1f}%)")
    print(f"- Outer diameters: {results['equiv_diameter_nm'].mean():.1f} ± {results['equiv_diameter_nm'].std():.1f} nm (mean ± SD)")
    print(f"Results saved to: {out_path}\n")