'''
Unit tests for the visualise slice renderer
'''

# Import external dependencies
import numpy, pandas, pytest
from matplotlib.patches import Circle
from types import SimpleNamespace

# Import internal EValuator objects
from evaluator.commands.visualise.utils import render
from evaluator.utils import io as ioutil

# PARAMS: the config values the renderer reads
PARAMS = SimpleNamespace(overlay_style='both', alpha_fill=0.35, contour_linewidth=1.0, label_fontsize=6, colourmap='tab20', figure_dpi=100, diameter_column='equiv_diameter_nm')

# VOX_NM: voxel size of the synthetic volume
VOX_NM = 2.0

# make_volume: solid sphere labelled 1, radius 10 voxels, centred at (z, y, x) = (20, 30, 40)
def make_volume() -> tuple[numpy.ndarray, numpy.ndarray]:
    zz, yy, xx = numpy.indices((41, 60, 80))
    labelled = (((zz - 20) ** 2 + (yy - 30) ** 2 + (xx - 40) ** 2) <= 100).astype(numpy.int32)
    tomo = numpy.random.default_rng(0).normal(size=labelled.shape).astype(numpy.float32)
    return tomo, labelled

# make_table: one analyse row for label 1, diameter 40 nm = 20 voxels, no centroid columns (older csv)
def make_table(**extra) -> pandas.DataFrame:
    return pandas.DataFrame([{'tomogram': 'lab.mrc', 'label': 1, 'equiv_diameter_nm': 40.0, 'measurement_units': 'nm', 'voxel_size_nm': VOX_NM, 'is_vesicle_like': True, **extra}])

# make_table_with_centroid: analyse row carrying the phase 1 centroid columns at the sphere centre
def make_table_with_centroid(**extra) -> pandas.DataFrame:
    return make_table(centroid_z_vox=20.0, centroid_y_vox=30.0, centroid_x_vox=40.0, **extra)

# make_scene: scene for the synthetic volume, from the MRC-derived centroids
def make_scene(**extra) -> render.Scene:
    tomo, labelled = make_volume()
    return render.make_scene(tomo, labelled, make_table(**extra), VOX_NM, PARAMS)

# circles: circle patches on a figure's only axes
def circles(fig) -> list[Circle]:
    return [p for p in fig.axes[0].patches if isinstance(p, Circle)]

# Define slice_radius tests
class TestSliceRadius:
    component = render.Component(1, (20.0, 30.0, 40.0), 20.0, 40.0, 'nm', False)

    def test_full_radius_at_centroid(self):
        assert render.slice_radius(self.component, 20) == pytest.approx(10.0)

    def test_shrinks_with_distance_in_z(self):
        assert render.slice_radius(self.component, 26) == pytest.approx(8.0)

    def test_none_at_and_beyond_the_pole(self):
        assert render.slice_radius(self.component, 30) is None
        assert render.slice_radius(self.component, 31) is None

# Define load_components tests
class TestLoadComponents:
    def test_centroid_and_diameter_in_voxels(self):
        (c,) = make_scene().components
        assert c.centroid == pytest.approx((20.0, 30.0, 40.0))
        assert c.diameter_vox == pytest.approx(20.0)

    def test_voxel_units_are_not_rescaled(self):
        tomo, labelled = make_volume()
        table = make_table(measurement_units='vox', equiv_diameter_nm=20.0)
        (c,) = render.load_components(labelled, table, None, diameter_column='equiv_diameter_nm')
        assert c.diameter_vox == pytest.approx(20.0)

    def test_voxel_size_falls_back_to_the_table(self):
        _, labelled = make_volume()
        (c,) = render.load_components(labelled, make_table(), None, diameter_column='equiv_diameter_nm')
        assert c.diameter_vox == pytest.approx(20.0)

    def test_flag_follows_is_vesicle_like(self):
        assert make_scene(is_vesicle_like=False).components[0].flagged

    def test_label_missing_from_volume_is_skipped(self):
        _, labelled = make_volume()
        assert render.load_components(labelled, make_table(label=7), VOX_NM, diameter_column='equiv_diameter_nm') == []

    def test_unknown_diameter_column_raises(self):
        _, labelled = make_volume()
        with pytest.raises(ValueError, match='nope'):
            render.load_components(labelled, make_table(), VOX_NM, diameter_column='nope')

    def test_csv_centroids_match_mrc_derived_within_tolerance(self):
        # the phase 1 centroid columns must agree with the centroid computed from the labelled volume
        _, labelled = make_volume()
        (from_mrc,) = render.load_components(labelled, make_table(), VOX_NM, diameter_column='equiv_diameter_nm')
        (from_csv,) = render.load_components(None, make_table_with_centroid(), VOX_NM, diameter_column='equiv_diameter_nm')
        assert from_csv.centroid == pytest.approx(from_mrc.centroid, abs=0.01)

    def test_csv_centroids_need_no_labelled_volume(self):
        (c,) = render.load_components(None, make_table_with_centroid(), VOX_NM, diameter_column='equiv_diameter_nm')
        assert c.centroid == pytest.approx((20.0, 30.0, 40.0))

    def test_no_centroids_and_no_volume_raises(self):
        with pytest.raises(ValueError, match='no centroid columns'):
            render.load_components(None, make_table(), VOX_NM, diameter_column='equiv_diameter_nm')

    def test_non_finite_diameter_is_skipped(self):
        table = make_table_with_centroid()
        table['equiv_diameter_nm'] = float('nan')
        assert render.load_components(None, table, VOX_NM, diameter_column='equiv_diameter_nm') == []

# Define read_table tests
class TestReadTable:
    def test_filters_to_the_labelled_file(self, tmp_path):
        path = tmp_path / 'r.csv'
        pandas.concat([make_table(), make_table(tomogram='other.mrc')]).to_csv(path, index=False)
        assert len(render.read_table(path, 'lab.mrc')) == 1

    def test_no_rows_raises(self, tmp_path):
        path = tmp_path / 'r.csv'
        make_table().to_csv(path, index=False)
        with pytest.raises(ValueError, match='no rows'):
            render.read_table(path, 'absent.mrc')

    def _analyse_and_model(self, tmp_path):
        analyse = tmp_path / 'a.csv'
        pandas.DataFrame({'tomogram': ['lab.mrc'] * 2, 'label': [1, 2], 'equiv_diameter_nm': [50.0, 60.0]}).to_csv(analyse, index=False)
        model_dir = tmp_path / 'model'
        model_dir.mkdir()
        ioutil.write_results([
            {'source_file': '/x/lab.mrc', 'label_id': 1, 'radius': 25.0, 'reliability': {'is_reliable': True}},
            {'source_file': '/x/lab.mrc', 'label_id': 2, 'radius': 30.0, 'reliability': {'is_reliable': False}},
        ], {}, model_dir / 'lab_model_results', 'json')
        return analyse, model_dir

    def test_model_adds_fitted_diameter_and_masks_unreliable_fits(self, tmp_path):
        analyse, model_dir = self._analyse_and_model(tmp_path)
        table = render.read_table(analyse, 'lab.mrc', model_dir)
        assert table['model_diameter_nm'].iloc[0] == 50.0
        assert pandas.isna(table['model_diameter_nm'].iloc[1])

    def test_model_without_rows_for_the_tomogram_raises(self, tmp_path):
        analyse, _ = self._analyse_and_model(tmp_path)
        other = tmp_path / 'other'
        other.mkdir()
        ioutil.write_results([{'source_file': '/x/zzz.mrc', 'label_id': 1, 'radius': 1.0}], {}, other / 'zzz_model_results', 'json')
        with pytest.raises(ValueError, match='no model rows'):
            render.read_table(analyse, 'lab.mrc', other)

    def test_directory_reads_only_the_matching_tomogram_file(self, tmp_path):
        ioutil.write_results(make_table().to_dict('records'), {}, tmp_path / 'lab_analyse_results', 'json')
        other = tmp_path / 'other_analyse_results.json'
        other.write_text('not json')   # would raise if it were read
        assert len(render.read_table(tmp_path, 'lab.mrc')) == 1

    def test_missing_stem_in_directory_raises_no_rows(self, tmp_path):
        ioutil.write_results(make_table().to_dict('records'), {}, tmp_path / 'lab_analyse_results', 'json')
        with pytest.raises(ValueError, match='no rows'):
            render.read_table(tmp_path, 'absent.mrc')

# Define draw_slice and render_slice tests
class TestRenderSlice:
    def test_raw_layer_draws_no_overlay(self):
        fig = render.render_slice(make_scene(), 20, render.Layers(), PARAMS)
        assert len(fig.axes[0].images) == 1 and not circles(fig)

    def test_segmentation_layer_adds_an_overlay_image(self):
        fig = render.render_slice(make_scene(), 20, render.Layers(segmentation=True), PARAMS)
        assert len(fig.axes[0].images) == 2 and not circles(fig)

    def test_segmentation_layer_without_volume_raises(self):
        tomo, _ = make_volume()
        scene = render.make_scene(tomo, None, make_table_with_centroid(), VOX_NM, PARAMS)
        with pytest.raises(ValueError, match='labelled volume'):
            render.render_slice(scene, 20, render.Layers(segmentation=True), PARAMS)

    def test_diameters_layer_without_volume_draws_circles(self):
        tomo, _ = make_volume()
        scene = render.make_scene(tomo, None, make_table_with_centroid(), VOX_NM, PARAMS)
        (centre,) = circles(render.render_slice(scene, 20, render.Layers(diameters=True), PARAMS))
        assert centre.center == pytest.approx((40.0, 30.0))

    def test_circle_radius_follows_the_sphere_cross_section(self):
        scene = make_scene()
        layers = render.Layers(diameters=True)
        (centre,) = circles(render.render_slice(scene, 20, layers, PARAMS))
        (off,) = circles(render.render_slice(scene, 26, layers, PARAMS))
        assert centre.radius == pytest.approx(10.0) and centre.center == pytest.approx((40.0, 30.0))
        assert off.radius == pytest.approx(8.0)

    def test_nothing_drawn_outside_the_sphere(self):
        assert not circles(render.render_slice(make_scene(), 35, render.Layers(diameters=True), PARAMS))

    def test_flagged_component_is_dashed(self):
        (c,) = circles(render.render_slice(make_scene(is_vesicle_like=False), 20, render.Layers(diameters=True), PARAMS))
        assert c.get_linestyle() == '--'

    def test_diameter_text_is_optional(self):
        scene = make_scene()
        plain = [t.get_text() for t in render.render_slice(scene, 20, render.Layers(diameters=True), PARAMS).axes[0].texts]
        full = [t.get_text() for t in render.render_slice(scene, 20, render.Layers(diameters=True, diameter_text=True), PARAMS).axes[0].texts]
        assert '1' in plain and '1: 40 nm' in full

    def test_segmentation_numbers_yield_to_circle_labels(self):
        scene = make_scene()
        texts = [t.get_text() for t in render.render_slice(scene, 20, render.Layers(segmentation=True, diameters=True), PARAMS).axes[0].texts]
        assert texts.count('1') == 1

    def test_view_stays_on_the_image(self):
        fig = render.render_slice(make_scene(), 20, render.Layers(diameters=True), PARAMS)
        assert fig.axes[0].get_xlim() == (-0.5, 79.5)

    def test_slice_out_of_range_raises(self):
        with pytest.raises(ValueError, match='out of range'):
            render.render_slice(make_scene(), 41, render.Layers(), PARAMS)

    def test_pixels_match_the_image_size(self):
        pixels = render.figure_to_array(render.render_slice(make_scene(), 20, render.Layers(), PARAMS))
        assert pixels.shape == (60, 80, 4) and pixels.dtype == numpy.uint8

# Define batch wrapper tests
class TestWrappers:
    def test_tile_slices_writes_an_image(self, tmp_path):
        out = tmp_path / 'tile.png'
        render.tile_slices(make_scene(), render.Layers(segmentation=True, diameters=True), 4, out, 'lab.mrc', PARAMS)
        assert out.stat().st_size > 0

    def test_single_slice_writes_an_image(self, tmp_path):
        out = tmp_path / 'one.png'
        render.single_slice(make_scene(), 20, render.Layers(segmentation=True), out, 'lab.mrc', PARAMS)
        assert out.stat().st_size > 0

    def test_slice_movie_writes_a_gif_with_a_frame_per_slice(self, tmp_path):
        from PIL import Image
        out = tmp_path / 'movie.gif'
        tomo, labelled = make_volume()
        scene = render.make_scene(tomo[:5], labelled[:5], make_table(), VOX_NM, PARAMS)
        render.slice_movie(scene, render.Layers(segmentation=True, diameters=True), out, 'lab.mrc', SimpleNamespace(**{**vars(PARAMS), 'fps': 5}))
        assert Image.open(out).n_frames == 5

# Define scale bar tests
class TestScaleBar:
    @pytest.mark.parametrize('target, expected', [(0.9, 0.5), (1.0, 1.0), (19.0, 10.0), (25.0, 20.0), (99.0, 50.0), (130.0, 100.0)])
    def test_nice_bar_is_the_longest_1_2_5_that_fits(self, target, expected):
        assert render.nice_bar_nm(target) == pytest.approx(expected)

    def test_bar_length_in_pixels_matches_its_label(self):
        # 80 px wide at 2 nm per voxel: a fifth is 32 nm, so a 20 nm bar of 10 voxels
        fig = render.render_slice(make_scene(), 20, render.Layers(scale_bar=True), PARAMS)
        ax = fig.axes[0]
        (bar,) = ax.lines
        assert numpy.ptp(bar.get_xdata()) == pytest.approx(10.0)
        assert '20 nm' in [t.get_text() for t in ax.texts]

    def test_no_bar_without_a_voxel_size(self):
        tomo, labelled = make_volume()
        scene = render.Scene(tomo, labelled, [], {}, None)
        assert not render.render_slice(scene, 20, render.Layers(scale_bar=True), PARAMS).axes[0].lines

    def test_off_by_default(self):
        assert not render.render_slice(make_scene(), 20, render.Layers(), PARAMS).axes[0].lines
