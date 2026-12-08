'''
=======================================
EValuator: LABEL COMPONENT MERGE UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import numpy

# ====================
# Import EValuator label utilities
# ====================
from evaluator.commands.label.utils.geometric_proxies import estimateCentroidRadius

# =========================
# DEFINE FUNCTION: findMergeGroups
# =========================
def findMergeGroups(
    component_points: dict[int, numpy.ndarray],
    centre_tol_factor: float,
    radius_tol_pct: float,
    concentric_radius_pct: float = 0.20,
    concentric_centre_frac: float = 0.25,
) -> list[list[int]]:
    '''
    Returns groups of label_ids that should be merged, based on centroid proximity and radius-estimate consistency using union-find
    '''
    label_ids = list(component_points)
    proxies = {label_id: estimateCentroidRadius(pts) for label_id, pts in component_points.items()}
    parent = {label_id: label_id for label_id in label_ids}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i, id_a in enumerate(label_ids):
        centroid_a, radius_a = proxies[id_a]
        for id_b in label_ids[i + 1:]:
            centroid_b, radius_b = proxies[id_b]
            if _shouldMerge(centroid_a, radius_a, centroid_b, radius_b, centre_tol_factor, radius_tol_pct, concentric_radius_pct, concentric_centre_frac):
                union(id_a, id_b)

    groups: dict[int, list[int]] = {}
    for label_id in label_ids:
        groups.setdefault(find(label_id), []).append(label_id)
    return list(groups.values())

# =========================
# DEFINE FUNCTION: _shouldMerge
# =========================
def _shouldMerge(centroid_a, radius_a, centroid_b, radius_b, centre_tol_factor, radius_tol_pct, concentric_radius_pct=0.20, concentric_centre_frac=0.25) -> bool:
    '''Mutually-consistent check: centroid proximity and radius agreement, unless the pair is concentric.'''
    centre_distance = float(numpy.linalg.norm(centroid_a - centroid_b))
    centre_ok = centre_distance <= centre_tol_factor * (radius_a + radius_b)
    if max(radius_a, radius_b) == 0:
        return False
    radius_diff = abs(radius_a - radius_b) / max(radius_a, radius_b)
    if not (centre_ok and radius_diff <= radius_tol_pct):
        return False
    # concentric signature: near-identical centre but clearly different radius; split fragments of one sphere share both
    return not _isConcentric(centre_distance, radius_a, radius_b, concentric_radius_pct, concentric_centre_frac)

# =========================
# DEFINE FUNCTION: _isConcentric
# =========================
def _isConcentric(centre_distance: float, radius_a: float, radius_b: float, concentric_radius_pct: float, concentric_centre_frac: float) -> bool:
    '''
    Near-identical centre but clearly different radius (multilamellar vesicle); split fragments of one sphere share both centre and radius
    '''
    if max(radius_a, radius_b) == 0:
        return False
    radius_diff = abs(radius_a - radius_b) / max(radius_a, radius_b)
    return centre_distance <= concentric_centre_frac * min(radius_a, radius_b) and radius_diff > concentric_radius_pct

# =========================
# DEFINE FUNCTION: applyMerges
# =========================
def applyMerges(labelled_volume: numpy.ndarray, merge_groups: list[list[int]]) -> numpy.ndarray:
    '''
    Relabel labelled_volume (on a copy) so every label_id in each merge group is replaced with the group's minimum label_id
    '''
    merged = labelled_volume.copy()
    for group in merge_groups:
        if len(group) <= 1:
            continue
        target = min(group)
        for label_id in group:
            if label_id != target:
                merged[merged == label_id] = target
    return merged

# =========================
# DEFINE FUNCTION: findNestedDuplicates
# =========================
def findNestedDuplicates(spheres: dict[int, tuple[numpy.ndarray, float, int]], centre_frac: float, max_overlap: float = 1.0, concentric_radius_pct: float = 0.20, concentric_centre_frac: float = 0.25) -> list[int]:
    '''
    label_ids to drop as duplicates where two fitted spheres have centres closer than centre_frac x sum of their radii
    '''
    if centre_frac <= 0 and max_overlap >= 1:
        return []
    dropped: set[int] = set()
    for id_a in sorted(spheres, key=lambda i: -spheres[i][2]):
        if id_a in dropped:
            continue
        centre_a, radius_a, _ = spheres[id_a]
        for id_b, (centre_b, radius_b, n_b) in spheres.items():
            if id_b == id_a or id_b in dropped or n_b > spheres[id_a][2]:
                continue
            distance = float(numpy.linalg.norm(centre_a - centre_b))
            if _isConcentric(distance, radius_a, radius_b, concentric_radius_pct, concentric_centre_frac):
                continue
            if distance < centre_frac * (radius_a + radius_b) or _overlapFraction(distance, radius_a, radius_b) > max_overlap:
                dropped.add(id_b)
    return sorted(dropped)

# ====================
# Define function: _overlapFraction
# ====================
def _overlapFraction(distance: float, radius_a: float, radius_b: float) -> float:
    '''
    Volume shared by two spheres as a fraction of the smaller sphere's volume (lens formula)
    '''
    small, large = sorted((radius_a, radius_b))
    if distance >= small + large:
        return 0.0
    if distance <= large - small:
        return 1.0
    lens = numpy.pi * (large + small - distance) ** 2 * (distance ** 2 + 2 * distance * (large + small) - 3 * (large - small) ** 2) / (12 * distance)
    return float(lens / (4 / 3 * numpy.pi * small ** 3))
