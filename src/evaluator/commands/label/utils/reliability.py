'''
=======================================
EValuator: LABEL RELIABILITY UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import csv
import numpy
from pathlib import Path
from skimage import measure

# ====================
# Import EValuator label utilities
# ====================
from evaluator.commands.label.utils.geometric_proxies import estimateArcCoverage, estimateFitRmse, estimateShellFraction

# =========================
# DEFINE CONSTANTS: reliability table
# =========================
RELIABILITY_COLUMNS = ['label', 'diameter_nm', 'centre_z_vox', 'centre_y_vox', 'centre_x_vox', 'n_voxels', 'rmse_nm', 'relative_rmse', 'shell_fraction', 'extent_ratio', 'arc_coverage', 'support', 'tier', 'reasons']

# =========================
# DEFINE FUNCTION: scoreComponents
# =========================
def scoreComponents(
    labelled_volume: numpy.ndarray,
    spheres: dict[int, tuple[numpy.ndarray, float, int]],
    voxel_size_nm: float | None,
    params,
) -> list[dict]:
    '''
    One reliability row per labelled component: how well its voxels support the fitted sphere, plus a tier (ok, borderline, weak)
    '''
    scale = voxel_size_nm or 1.0
    stretch = numpy.array([params.z_scale, 1.0, 1.0])
    rows = []
    for component in measure.regionprops(labelled_volume):
        centre, radius, n_voxels = spheres[component.label]
        points = component.coords * stretch
        extent = float(numpy.max(points.max(axis=0) - points.min(axis=0) + 1))
        rmse_nm = estimateFitRmse(points, centre, radius) * scale
        # voxels a fully segmented membrane of this area would hold; z stretch dilutes them by about the mean of 1 and z_scale (as in the splitter)
        expected = 4 * numpy.pi * (radius * scale) ** 2 * params.membrane_thickness_nm / scale ** 3 * 2 / (1 + params.z_scale)
        row = {
            'label': component.label,
            'diameter_nm': 2 * radius * scale,
            'centre_z_vox': centre[0] / params.z_scale,
            'centre_y_vox': centre[1],
            'centre_x_vox': centre[2],
            'n_voxels': n_voxels,
            'rmse_nm': rmse_nm,
            'relative_rmse': rmse_nm / (radius * scale) if radius > 0 else float('inf'),
            'shell_fraction': estimateShellFraction(points, centre, radius, params.fit_tolerance_nm / scale),
            'extent_ratio': 2 * radius / extent if extent > 0 else 0.0,
            'arc_coverage': estimateArcCoverage(points, centre, radius),
            # no voxel size means no physical thickness, so support is unknown
            'support': n_voxels / expected if voxel_size_nm and expected > 0 else None,
        }
        row['tier'], row['reasons'] = classifyReliability(row, params)
        rows.append(row)
    return rows

# =========================
# DEFINE FUNCTION: classifyReliability
# =========================
def classifyReliability(row: dict, params) -> tuple[str, str]:
    '''
    Tier from how many of three criteria fail (0 ok, 1 borderline, 2 or more weak), and the failed criteria
    '''
    failed = []
    if row['rmse_nm'] > max(params.reliability_max_rmse_nm, params.reliability_max_rmse_rel * row['diameter_nm'] / 2):
        failed.append('rmse')
    if row['support'] is not None and not params.reliability_min_support <= row['support'] <= params.reliability_max_support:
        failed.append('support')
    if row['arc_coverage'] < params.reliability_min_arc_coverage:
        failed.append('coverage')
    return ('ok', 'borderline', 'weak')[min(len(failed), 2)], ';'.join(failed)

# =========================
# DEFINE FUNCTION: writeReliabilityTable
# =========================
def writeReliabilityTable(rows: list[dict], path: Path) -> None:
    '''
    Write the reliability rows as CSV (empty cell where a value is unknown)
    '''
    with open(path, 'w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=RELIABILITY_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ('' if v is None else (f'{v:.4f}' if isinstance(v, float) else v)) for k, v in row.items()})
