# ====================
# Import external dependencies
# ====================
import numpy as np, pytest

# ====================
# Import internal dependencies
# ====================
from evaluator.commands.label.utils.geometric_proxies import estimateCentroidRadius, estimateArcCoverage, estimateShellFraction, estimateFitRmse, fitSphere
from evaluator.commands.label.utils.filters import sphereOvershoot
from evaluator.commands.label.utils.merge import findMergeGroups, applyMerges, findNestedDuplicates, _overlapFraction
from evaluator.commands.label.label import _touchesFace
from evaluator.commands.label.utils.reliability import RELIABILITY_COLUMNS, classifyReliability, scoreComponents, writeReliabilityTable
from evaluator.utils.config import LabelConfig

# ====================
# Define point-cloud generator helpers
# ====================
def _sphere_points(centre=(0.0, 0.0, 0.0), radius=10.0, n=2000):
    rng = np.random.default_rng(0)
    vecs = rng.normal(size=(n, 3))
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs * radius + np.asarray(centre)

def _rotate_to_pole(points, pole):
    '''Rotate points generated around +z so +z maps onto unit vector pole'''
    pole = pole / np.linalg.norm(pole)
    z = np.array([0.0, 0.0, 1.0])
    axis = np.cross(z, pole)
    sin_angle = np.linalg.norm(axis)
    cos_angle = np.dot(z, pole)
    if sin_angle < 1e-12:
        return points if cos_angle > 0 else points * np.array([1.0, -1.0, -1.0])
    axis /= sin_angle
    K = np.array([
        [0, -axis[2], axis[1]],
        [axis[2], 0, -axis[0]],
        [-axis[1], axis[0], 0],
    ])
    R = np.eye(3) + K * sin_angle + K @ K * (1 - cos_angle)
    return points @ R.T

def _cap_points(centre=(0.0, 0.0, 0.0), radius=10.0, pole=(0, 0, 1), half_angle_deg=30.0, n=500):
    rng = np.random.default_rng(0)
    cos_min = np.cos(np.radians(half_angle_deg))
    cos_theta = rng.uniform(cos_min, 1.0, n)
    sin_theta = np.sqrt(1 - cos_theta ** 2)
    phi = rng.uniform(0, 2 * np.pi, n)
    local = np.stack([sin_theta * np.cos(phi), sin_theta * np.sin(phi), cos_theta], axis=1)
    local = _rotate_to_pole(local, np.asarray(pole, dtype=float))
    return local * radius + np.asarray(centre)

# ====================
# Define arc-coverage estimator tests
# ====================
class TestEstimateArcCoverage:
    def test_full_sphere_near_one(self):
        pts = _sphere_points()
        centroid, radius = estimateCentroidRadius(pts)
        assert estimateArcCoverage(pts, centroid, radius) > 0.9

    def test_single_cap_below_threshold(self):
        pts = _cap_points(half_angle_deg=20.0)
        centroid, radius = estimateCentroidRadius(pts)
        assert estimateArcCoverage(pts, centroid, radius) < 0.4

    def test_two_opposing_arcs_combined_exceeds_either_alone(self):
        cap_a = _cap_points(pole=(0, 0, 1), half_angle_deg=25.0)
        cap_b = _cap_points(pole=(0, 0, -1), half_angle_deg=25.0)
        centroid_a, radius_a = estimateCentroidRadius(cap_a)
        coverage_a = estimateArcCoverage(cap_a, centroid_a, radius_a)
        combined = np.concatenate([cap_a, cap_b])
        centroid_c, radius_c = estimateCentroidRadius(combined)
        coverage_c = estimateArcCoverage(combined, centroid_c, radius_c)
        assert coverage_a < 0.4
        assert coverage_c > coverage_a

    def test_empty_points_returns_zero(self):
        assert estimateArcCoverage(np.empty((0, 3)), np.zeros(3), 1.0) == 0.0

# ====================
# Define sphere-fit tests
# ====================
class TestSphereFit:
    def test_fit_recovers_centre_and_radius(self):
        centre, radius = fitSphere(_sphere_points(centre=(5.0, -3.0, 2.0), radius=12.0))
        assert np.allclose(centre, (5.0, -3.0, 2.0), atol=0.1) and abs(radius - 12.0) < 0.1

    def test_fit_locates_shallow_cap(self):
        centre, radius = fitSphere(_cap_points(centre=(0, 0, 0), pole=(0, 0, 1), half_angle_deg=40.0))
        assert abs(radius - 10.0) < 0.5

    def test_rmse_zero_on_surface_high_on_sheet(self):
        pts = _sphere_points()
        assert estimateFitRmse(pts, np.zeros(3), 10.0) < 1e-6
        sheet = np.c_[np.random.default_rng(2).uniform(-30, 30, size=(500, 2)), np.zeros(500)]
        assert estimateFitRmse(sheet, np.zeros(3), 10.0) > 5.0

# ====================
# Define shell-fraction estimator tests
# ====================
class TestEstimateShellFraction:
    def test_sphere_surface_near_one(self):
        assert estimateShellFraction(_sphere_points(), np.zeros(3), 10.0, 2.5) > 0.9

    def test_solid_ball_low(self):
        rng = np.random.default_rng(1)
        pts = rng.uniform(-1, 1, size=(4000, 3))
        pts = pts[np.linalg.norm(pts, axis=1) <= 1] * 10
        assert estimateShellFraction(pts, np.zeros(3), 10.0, 2.5) < 0.6

    def test_empty_points_returns_zero(self):
        assert estimateShellFraction(np.empty((0, 3)), np.zeros(3), 1.0, 2.5) == 0.0

# ====================
# Define sphere overshoot tests
# ====================
class TestSphereOvershoot:
    def test_inside_volume_is_zero(self):
        assert sphereOvershoot(np.array([50.0, 50.0, 50.0]), 20.0, (100, 100, 100)) == 0.0

    def test_flush_with_face_is_zero_and_cut_sphere_positive(self):
        assert sphereOvershoot(np.array([50.0, 20.0, 50.0]), 20.0, (100, 100, 100)) == 0.0
        assert sphereOvershoot(np.array([50.0, 0.0, 50.0]), 20.0, (100, 100, 100)) == pytest.approx(0.5)

    def test_z_faces_ignored(self):
        assert sphereOvershoot(np.array([0.0, 50.0, 50.0]), 20.0, (100, 100, 100)) == 0.0

# ====================
# Define duplicate detection tests
# ====================
class TestFindNestedDuplicates:
    def test_concentric_keeps_larger_component(self):
        # off-centre nest (not the concentric signature): the smaller component is dropped
        spheres = {1: (np.zeros(3), 80.0, 1000), 2: (np.array([30.0, 0, 0]), 50.0, 400)}
        assert findNestedDuplicates(spheres, 0.5) == [2]

    def test_separate_spheres_kept_and_disabled_when_zero(self):
        spheres = {1: (np.zeros(3), 40.0, 1000), 2: (np.array([100.0, 0, 0]), 40.0, 900)}
        assert findNestedDuplicates(spheres, 0.5) == []
        near = {1: (np.zeros(3), 40.0, 1000), 2: (np.array([1.0, 0, 0]), 40.0, 900)}
        assert findNestedDuplicates(near, 0.0) == []

    def test_overlap_pruning(self):
        # two equal spheres, centres 0.8 diameters apart: not concentric by centre_frac but heavily overlapping
        overlapping = {1: (np.zeros(3), 40.0, 1000), 2: (np.array([30.0, 0, 0]), 40.0, 900)}
        assert findNestedDuplicates(overlapping, 0.0, 0.1) == [2]
        assert findNestedDuplicates(overlapping, 0.0, 1.0) == []
        touching = {1: (np.zeros(3), 40.0, 1000), 2: (np.array([75.0, 0, 0]), 40.0, 900)}
        assert findNestedDuplicates(touching, 0.0, 0.1) == []

    def test_concentric_multilamellar_pair_kept(self):
        # inner vesicle at the same centre with clearly smaller radius: kept even though fully inside
        multilamellar = {1: (np.zeros(3), 80.0, 1000), 2: (np.array([2.0, 0, 0]), 50.0, 400)}
        assert findNestedDuplicates(multilamellar, 0.5, 0.35) == []
        # same radius at the same centre is a repeated fit, still dropped
        repeated = {1: (np.zeros(3), 80.0, 1000), 2: (np.array([2.0, 0, 0]), 78.0, 400)}
        assert findNestedDuplicates(repeated, 0.5, 0.35) == [2]

class TestOverlapFraction:
    def test_limits(self):
        assert _overlapFraction(100.0, 20.0, 30.0) == 0.0
        assert _overlapFraction(5.0, 20.0, 30.0) == 1.0
        assert _overlapFraction(30.0, 20.0, 20.0) == pytest.approx(11 / 128)  # pi (2r-d)^2 (d+4r) / 12 over 4/3 pi r^3 at r=20, d=30

# ====================
# Define face-touch tests
# ====================
class TestTouchesFace:
    def test_touching_and_interior(self):
        assert _touchesFace((0, 10, 10, 20, 20, 20), (100, 100, 100))
        assert _touchesFace((10, 10, 10, 20, 20, 99), (100, 100, 100))
        assert not _touchesFace((10, 10, 10, 20, 20, 20), (100, 100, 100))

# ====================
# Define reliability tests
# ====================
class TestClassifyReliability:
    def _row(self, **overrides):
        return {'rmse_nm': 2.0, 'diameter_nm': 100.0, 'support': 0.8, 'arc_coverage': 0.7, **overrides}

    def test_tier_counts_failed_criteria(self):
        params = LabelConfig()
        assert classifyReliability(self._row(), params) == ('ok', '')
        assert classifyReliability(self._row(rmse_nm=5.0), params) == ('borderline', 'rmse')
        assert classifyReliability(self._row(support=0.05, arc_coverage=0.1), params) == ('weak', 'support;coverage')

    def test_rmse_allowance_scales_with_radius_and_support_has_an_upper_bound(self):
        params = LabelConfig()
        # same 3.5 nm rmse: fine on a 100 nm vesicle (allows 4 nm), too high on a 24 nm one (allows 3 nm)
        assert classifyReliability(self._row(rmse_nm=3.5), params)[0] == 'ok'
        assert classifyReliability(self._row(rmse_nm=3.5, diameter_nm=24.0), params) == ('borderline', 'rmse')
        assert classifyReliability(self._row(support=2.0), params) == ('borderline', 'support')

    def test_unknown_support_is_not_a_failure(self):
        assert classifyReliability(self._row(support=None), LabelConfig())[0] == 'ok'

class TestScoreComponents:
    def _volume(self):
        # a full hollow sphere shell and a small cap of another, in one volume
        vol = np.zeros((60, 120, 60), dtype=np.uint16)
        zz, yy, xx = np.indices(vol.shape)
        dist = np.sqrt((zz - 30) ** 2 + (yy - 30) ** 2 + (xx - 30) ** 2)
        vol[np.abs(dist - 15) <= 1.5] = 1
        cap = (np.abs(np.sqrt((zz - 30) ** 2 + (yy - 90) ** 2 + (xx - 30) ** 2) - 15) <= 1.5) & (zz > 30 + 11)
        vol[cap] = 2
        return vol

    def test_full_shell_ok_and_cap_flagged(self):
        vol = self._volume()
        spheres = {}
        for label_id in (1, 2):
            coords = np.argwhere(vol == label_id).astype(float)
            centre, radius = fitSphere(coords)
            spheres[label_id] = (centre, radius, len(coords))
        rows = {row['label']: row for row in scoreComponents(vol, spheres, 1.0, LabelConfig())}
        assert rows[1]['tier'] == 'ok' and abs(rows[1]['diameter_nm'] - 30) < 1
        assert rows[2]['tier'] != 'ok' and 'coverage' in rows[2]['reasons']

    def test_table_written_with_all_columns(self, tmp_path):
        vol = self._volume()
        coords = np.argwhere(vol == 1).astype(float)
        centre, radius = fitSphere(coords)
        rows = scoreComponents(vol * (vol == 1), {1: (centre, radius, len(coords))}, 1.0, LabelConfig())
        writeReliabilityTable(rows, tmp_path / 'r.csv')
        header, *body = (tmp_path / 'r.csv').read_text().splitlines()
        assert header.split(',') == RELIABILITY_COLUMNS and len(body) == 1

# ====================
# Define merge heuristic tests
# ====================
class TestFindMergeGroups:
    def test_split_pair_same_source_merges(self):
        cap_a = _cap_points(centre=(0, 0, 0), pole=(0, 0, 1), half_angle_deg=25.0)
        cap_b = _cap_points(centre=(0, 0, 0), pole=(0, 0, -1), half_angle_deg=25.0)
        groups = findMergeGroups({1: cap_a, 2: cap_b}, centre_tol_factor=1.5, radius_tol_pct=0.30)
        assert sorted(groups[0]) == [1, 2]

    def test_separate_vesicles_not_merged(self):
        pts_a = _sphere_points(centre=(0, 0, 0), radius=10.0)
        # centre_tol_factor=1.5 * (10+10) = 30 is the merge boundary
        pts_b = _sphere_points(centre=(31, 0, 0), radius=10.0)
        groups = findMergeGroups({1: pts_a, 2: pts_b}, centre_tol_factor=1.5, radius_tol_pct=0.30)
        assert sorted(sorted(g) for g in groups) == [[1], [2]]

    def test_chain_merge_transitive(self):
        pts_a = _sphere_points(centre=(0, 0, 0), radius=5.0)
        pts_b = _sphere_points(centre=(7, 0, 0), radius=5.0)
        pts_c = _sphere_points(centre=(14, 0, 0), radius=5.0)
        groups = findMergeGroups(
            {1: pts_a, 2: pts_b, 3: pts_c}, centre_tol_factor=1.5, radius_tol_pct=0.30
        )
        assert sorted(groups[0]) == [1, 2, 3]

    def test_concentric_pair_not_merged(self):
        # 23% radius difference passes merge_radius_tol_pct (0.30) but is concentric
        outer = _sphere_points(centre=(0, 0, 0), radius=13.0)
        inner = _sphere_points(centre=(0, 0, 0), radius=10.0)
        groups = findMergeGroups({1: outer, 2: inner}, centre_tol_factor=1.5, radius_tol_pct=0.30)
        assert sorted(sorted(g) for g in groups) == [[1], [2]]

    def test_concentric_same_radius_still_merges(self):
        a = _sphere_points(centre=(0, 0, 0), radius=10.0)
        b = _sphere_points(centre=(0, 0, 0), radius=10.0)
        groups = findMergeGroups({1: a, 2: b}, centre_tol_factor=1.5, radius_tol_pct=0.30)
        assert sorted(groups[0]) == [1, 2]

    def test_concentric_guard_can_be_relaxed(self):
        outer = _sphere_points(centre=(0, 0, 0), radius=13.0)
        inner = _sphere_points(centre=(0, 0, 0), radius=10.0)
        groups = findMergeGroups({1: outer, 2: inner}, centre_tol_factor=1.5, radius_tol_pct=0.30, concentric_radius_pct=0.50)
        assert sorted(groups[0]) == [1, 2]

    def test_default_centre_tol_does_not_fuse_neighbours(self):
        pts_a = _sphere_points(centre=(0, 0, 0), radius=5.0)
        pts_b = _sphere_points(centre=(7, 0, 0), radius=5.0)
        groups = findMergeGroups({1: pts_a, 2: pts_b}, centre_tol_factor=LabelConfig().merge_centre_tol_factor, radius_tol_pct=0.30)
        assert sorted(sorted(g) for g in groups) == [[1], [2]]

    def test_concentric_centre_frac_zero_disables_guard(self):
        outer = _sphere_points(centre=(0, 0, 0), radius=13.0)
        inner = _sphere_points(centre=(0, 0, 0), radius=10.0)
        groups = findMergeGroups({1: outer, 2: inner}, centre_tol_factor=1.5, radius_tol_pct=0.30, concentric_centre_frac=0.0)
        assert sorted(groups[0]) == [1, 2]

class TestApplyMerges:
    def test_voxel_count_preserved(self):
        vol = np.zeros((10, 10, 10), dtype=np.int32)
        vol[0:5, 0, 0] = 1
        vol[5:10, 0, 0] = 2
        merged = applyMerges(vol, [[1, 2]])
        assert np.sum(merged == 1) == 10
        assert 2 not in np.unique(merged)

    def test_group_of_one_is_noop(self):
        vol = np.zeros((5, 5, 5), dtype=np.int32)
        vol[0, 0, 0] = 1
        merged = applyMerges(vol, [[1]])
        assert np.array_equal(merged, vol)
# -- Define labelled dtype test ----------
class TestLabelDtype:
    def test_small_label_values_use_uint16(self):
        """Labels within uint16 range are written as uint16."""
        from evaluator.commands.label.label import labelDtype
        labelled = np.zeros((4, 4, 4), dtype=np.int32)
        labelled[1, 1, 1] = 3
        assert labelDtype(labelled) is np.uint16

    def test_label_above_65535_falls_back_to_float32(self):
        """A label of 70000 cannot fit uint16, so float32 is used."""
        from evaluator.commands.label.label import labelDtype
        labelled = np.zeros((4, 4, 4), dtype=np.int32)
        labelled[0, 0, 0] = 70000
        assert labelDtype(labelled) is np.float32

    def test_empty_volume_uses_uint16(self):
        """An empty volume has no labels and must not raise on max()."""
        from evaluator.commands.label.label import labelDtype
        assert labelDtype(np.zeros((0, 4, 4), dtype=np.int32)) is np.uint16

# ====================
# Define RANSAC split tests
# ====================
class TestSplitComponents:
    def test_peels_sphere_off_flat_sheet(self):
        from evaluator.commands.label.utils.split import splitComponents
        vol = np.zeros((60, 80, 80), dtype=np.uint16)
        vol[5:8, 5:75, 5:75] = 1     # flat sheet, 3 voxels thick
        zz, yy, xx = np.indices(vol.shape)
        dist = np.sqrt((zz - 35) ** 2 + (yy - 40) ** 2 + (xx - 40) ** 2)
        vol[(np.abs(dist - 15) <= 1.5) & (zz > 8)] = 1   # hollow sphere shell above the sheet, touching nothing
        # connect them via one shared component label
        out, split_map, spheres = splitComponents(vol, [1], 1.0, min_diameter_nm=10, max_diameter_nm=100, tolerance_nm=2.5, min_arc_coverage=0.3)
        assert split_map.get(1) and len(split_map[1]) >= 1
        (piece,) = split_map[1][:1]
        centre, radius = spheres[piece]
        assert abs(radius - 15) < 3 and np.linalg.norm(centre - np.array([35, 40, 40])) < 3
        assert not (out == 1).any()   # remainder removed by default

    def test_no_sphere_leaves_component_untouched(self):
        from evaluator.commands.label.utils.split import splitComponents
        vol = np.zeros((20, 60, 60), dtype=np.uint16)
        vol[5:8, 5:55, 5:55] = 1
        out, split_map, _ = splitComponents(vol, [1], 1.0, min_diameter_nm=20, max_diameter_nm=100, tolerance_nm=1.0, min_arc_coverage=0.3)
        assert split_map == {} and (out == vol).all()
