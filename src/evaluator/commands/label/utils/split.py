'''
=======================================
EValuator: LABEL COMPONENT SPLITTING UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import numpy

# ====================
# Import EValuator label utilities
# ====================
from evaluator.commands.label.utils.geometric_proxies import estimateArcCoverage, fitSphere

# =========================
# DEFINE CONSTANTS: RANSAC sampling
# =========================
N_SUBSAMPLE = 60000     # points sampled from a component for hypothesis scoring
N_HYPOTHESES = 4000     # random 4-point spheres tried per peel
N_RERANK = 15           # top hypotheses (by inliers) re-scored by refined fit and arc coverage
MAX_SPHERES = 30        # peel at most this many spheres per component
MIN_INLIER_FRACTION = 1 / 200   # sphere must hold this fraction of the subsample (ceiling: vesicles smaller than this share of a huge cluster are missed)
MIN_SUPPORT = 0.25      # a sphere's inliers must reach this fraction of what a fully segmented membrane of its area would give (rejects big spheres that merely cross many membranes)
MIN_PIECE_COVERAGE = 0.30   # floor on the arc coverage of a peeled sphere (a flat patch tangent to a small sphere must not pass as a vesicle)
MIN_INLIERS = 100       # and at least this many sampled points, so arc coverage on the sample stays meaningful

# =========================
# DEFINE FUNCTION: splitComponents
# =========================
def splitComponents(
    labelled_volume: numpy.ndarray,
    candidates: list[int],
    voxel_size_nm: float,
    min_diameter_nm: float,
    max_diameter_nm: float,
    tolerance_nm: float,
    min_arc_coverage: float,
    membrane_thickness_nm: float = 2.6,
    keep_remainder: bool = False,
    z_scale: float = 1.0,
    seed: int = 0,
) -> tuple[numpy.ndarray, dict[int, list[int]], dict[int, tuple[numpy.ndarray, float]]]:
    '''
    Peel sphere-like pieces (RANSAC) off each candidate component
    '''
    split = labelled_volume.copy()
    next_label = int(split.max()) + 1
    new_labels: dict[int, list[int]] = {}
    piece_spheres: dict[int, tuple[numpy.ndarray, float]] = {}
    rng = numpy.random.default_rng(seed)
    for label_id in candidates:
        coords = numpy.argwhere(split == label_id)
        points_nm = coords * numpy.array([z_scale, 1.0, 1.0]) * voxel_size_nm
        spheres = _peelSpheres(points_nm, min_diameter_nm / 2, max_diameter_nm / 2, tolerance_nm, min_arc_coverage, membrane_thickness_nm / voxel_size_nm ** 3 * 2 / (1 + z_scale), rng)  # stretching z dilutes the voxels per membrane area by about the mean of 1 and z_scale
        if not spheres:
            continue
        # assign each voxel to the closest sphere surface it lies within tolerance of
        assignment = numpy.zeros(len(points_nm), dtype=int)
        best = numpy.full(len(points_nm), numpy.inf)
        for index, (centre, radius) in enumerate(spheres, start=1):
            residual = numpy.abs(numpy.linalg.norm(points_nm - centre, axis=1) - radius)
            closer = (residual <= tolerance_nm) & (residual < best)
            assignment[closer] = index
            best[closer] = residual[closer]
        new_labels[label_id] = []
        for index in range(1, len(spheres) + 1):
            members = coords[assignment == index]
            if len(members) == 0:
                continue
            split[tuple(members.T)] = next_label
            new_labels[label_id].append(next_label)
            centre, radius = spheres[index - 1]
            piece_spheres[next_label] = (centre / voxel_size_nm, radius / voxel_size_nm)
            next_label += 1
        if not keep_remainder:
            split[split == label_id] = 0
    return split, new_labels, piece_spheres

# =========================
# DEFINE FUNCTION: _peelSpheres
# =========================
def _peelSpheres(points: numpy.ndarray, r_min: float, r_max: float, tolerance: float, min_coverage: float, voxels_per_nm2: float, rng: numpy.random.Generator) -> list[tuple[numpy.ndarray, float]]:
    '''
    Sequential RANSAC: repeatedly fit the sphere holding the most surface-like points, remove its inliers, repeat
    '''
    sample = points[rng.choice(len(points), size=min(N_SUBSAMPLE, len(points)), replace=False)]
    # sampled points per nm2 of a fully segmented membrane
    density = voxels_per_nm2 * len(sample) / len(points)
    min_inliers = max(int(len(sample) * MIN_INLIER_FRACTION), MIN_INLIERS if len(sample) >= 10 * MIN_INLIERS else 4)
    pool = sample
    spheres: list[tuple[numpy.ndarray, float]] = []
    for _ in range(MAX_SPHERES):
        if len(pool) < min_inliers:
            break
        best = _bestSphere(pool, r_min, r_max, tolerance, min_coverage, min_inliers, density, rng)
        if best is None:
            break
        centre, radius, inliers = best
        spheres.append((centre, radius))
        pool = pool[~inliers]
    return spheres

# =========================
# DEFINE FUNCTION: _bestSphere
# =========================
def _bestSphere(pool: numpy.ndarray, r_min: float, r_max: float, tolerance: float, min_coverage: float, min_inliers: int, density: float, rng: numpy.random.Generator):
    '''
    Best (centre, radius, inlier mask) among random 4-point spheres, re-ranked by inlier count x arc coverage so flat patches (huge radius) lose
    '''
    four = _localFourPoints(pool, r_min, r_max, rng)
    centres, radii = _sphereFromFourPoints(four)
    ok = numpy.isfinite(radii) & (radii >= r_min) & (radii <= r_max)
    centres, radii = centres[ok], radii[ok]
    if len(radii) == 0:
        return None
    counts = numpy.empty(len(radii), dtype=int)
    for start in range(0, len(radii), 200):
        distances = numpy.linalg.norm(pool[None] - centres[start:start + 200, None], axis=2)
        counts[start:start + 200] = (numpy.abs(distances - radii[start:start + 200, None]) <= tolerance).sum(axis=1)
    # only hypotheses with enough support (inliers per sphere area) compete, so a big sphere cannot win just by crossing many membranes; of those, most inliers first
    supported = (counts >= min_inliers) & (counts >= MIN_SUPPORT * density * 4 * numpy.pi * radii ** 2)
    best, best_score = None, 0.0
    for h in numpy.argsort(numpy.where(supported, counts, -1))[::-1][:N_RERANK]:
        if not supported[h]:
            break
        inliers = numpy.abs(numpy.linalg.norm(pool - centres[h], axis=1) - radii[h]) <= tolerance
        if inliers.sum() < 4:
            continue
        centre, radius = fitSphere(pool[inliers])
        if not (r_min <= radius <= r_max):
            continue
        inliers = numpy.abs(numpy.linalg.norm(pool - centre, axis=1) - radius) <= tolerance
        coverage = estimateArcCoverage(pool[inliers], centre, radius)
        min_coverage = max(min_coverage, MIN_PIECE_COVERAGE)
        if inliers.sum() < min_inliers or coverage < min_coverage or inliers.sum() < MIN_SUPPORT * density * 4 * numpy.pi * radius ** 2:
            continue
        score = float(inliers.sum()) * min(1.0, coverage / min_coverage)
        if score > best_score:
            best, best_score = (centre, radius, inliers), score
    return best

# =========================
# DEFINE FUNCTION: _localFourPoints
# =========================
def _localFourPoints(pool: numpy.ndarray, r_min: float, r_max: float, rng: numpy.random.Generator) -> numpy.ndarray:
    '''
    Random 4-point sets where the last 3 points lie within one sphere diameter (log-uniform in r_min..r_max) of the first
    '''
    seeds = rng.integers(0, len(pool), size=N_HYPOTHESES)
    reach = 2 * numpy.exp(rng.uniform(numpy.log(r_min), numpy.log(r_max), size=N_HYPOTHESES))
    four = numpy.empty((N_HYPOTHESES, 4, 3))
    four[:, 0] = pool[seeds]
    for start in range(0, N_HYPOTHESES, 200):
        block = slice(start, start + 200)
        near = numpy.linalg.norm(pool[None] - four[block, 0][:, None], axis=2) <= reach[block, None]
        near[numpy.arange(len(near)), seeds[block]] = False    # never reuse the seed point
        # the 3 nearest-by-random-key members of each seed's neighbourhood
        keys = numpy.where(near, rng.random(near.shape), -1.0)
        four[block, 1:] = pool[numpy.argpartition(-keys, 3, axis=1)[:, :3]]
    return four

# =========================
# DEFINE FUNCTION: _sphereFromFourPoints
# =========================
def _sphereFromFourPoints(four: numpy.ndarray) -> tuple[numpy.ndarray, numpy.ndarray]:
    '''
    Exact sphere through each (N, 4, 3) point set
    '''
    A = 2 * (four[:, 1:] - four[:, :1])
    b = (four[:, 1:] ** 2).sum(-1) - (four[:, :1] ** 2).sum(-1)
    valid = numpy.abs(numpy.linalg.det(A)) > 1e-6
    centres = numpy.full((len(four), 3), numpy.nan)
    centres[valid] = numpy.linalg.solve(A[valid], b[valid][..., None])[..., 0]
    return centres, numpy.linalg.norm(four[:, 0] - centres, axis=1)
