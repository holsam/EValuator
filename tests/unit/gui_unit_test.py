'''
EValuator: unit tests for visualise gui
'''

# Import external dependencies
import os, numpy, pandas, pytest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from PIL import Image
from PySide6.QtWidgets import QApplication

# Import internal EValuator objects
from evaluator.commands.visualise.gui.window import MainWindow
from evaluator.commands.visualise.utils import render as renderutil
from evaluator.utils import mrc as mrcutil
from export_unit_test import PARAMS, write_inputs

# app: one QApplication for the session
@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])

# make_window: gui over the synthetic sphere, with or without the labelled volume
def make_window(tmp_path, *, with_labelled: bool = True) -> MainWindow:
    tomogram, labelled, csv = write_inputs(tmp_path)
    tomo, _ = mrcutil.readMRCFile(tomogram)
    if with_labelled:
        lab, voxel_size_nm = mrcutil.readMRCFile(labelled)
    else:
        # without the labelled volume the table must carry the centroids
        table = pandas.read_csv(csv)
        table[['centroid_z_vox', 'centroid_y_vox', 'centroid_x_vox']] = [10.0, 20.0, 30.0]
        table.to_csv(csv, index=False)
        lab, voxel_size_nm = None, 20.0
    scene = renderutil.make_scene(tomo, lab, renderutil.read_table(csv, 'lab.mrc'), voxel_size_nm, PARAMS)
    return MainWindow(scene, PARAMS, sources=(tomogram, labelled if with_labelled else None, csv), out_dir=tmp_path / 'out', table_name='lab.mrc')

# window: gui over the synthetic sphere, exporting to tmp_path
@pytest.fixture
def window(app, tmp_path):
    return make_window(tmp_path)

# Define layer toggle tests
class TestLayers:
    def test_starts_on_the_middle_slice_with_everything_on(self, window):
        assert window.slider.value() == 10
        assert window.layers() == renderutil.Layers(segmentation=True, diameters=True, diameter_text=False, scale_bar=True)

    def test_presets_switch_layers(self, window):
        window.radios[0].setChecked(True)
        assert not window.layers().segmentation and not window.layers().diameters
        window.radios[1].setChecked(True)
        assert window.layers().segmentation and not window.layers().diameters

    def test_raw_with_diameters_preset(self, window):
        window.radios[3].setChecked(True)
        assert window.layers() == renderutil.Layers(segmentation=False, diameters=True, diameter_text=False, scale_bar=True)

    def test_diameter_values_only_apply_with_diameters(self, window):
        window.text_box.setChecked(True)
        assert window.layers().diameter_text
        window.radios[1].setChecked(True)
        assert not window.layers().diameter_text

    def test_canvas_shows_the_slice_at_native_size(self, window):
        assert window.canvas.image_size() == (60, 40)

    def test_slider_changes_the_slice_label(self, window):
        window.slider.setValue(3)
        assert window.z_label.text() == 'z = 3 of 19'

    def test_cache_is_bounded(self, window):
        for z in range(20):
            window.slider.setValue(z)
            for i in (0, 1, 2):
                window.radios[i].setChecked(True)
        assert len(window._cache) <= 64

# Define no-labelled-volume tests
class TestWithoutSegmentation:
    def test_segmentation_presets_are_disabled_and_default_is_raw_with_diameters(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        assert not window.radios[1].isEnabled() and not window.radios[2].isEnabled()
        assert window.layers() == renderutil.Layers(segmentation=False, diameters=True, diameter_text=False, scale_bar=True)

    def test_disabled_preset_key_is_ignored(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        window._select(1)
        assert window.group.checkedId() == 3

    def test_raw_with_diameters_export_writes_a_figure(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        window.format_box.setCurrentText('png')
        window.export()
        assert len(list((tmp_path / 'out').glob('*.png'))) == 1

# Define export tests
class TestExport:
    def test_export_writes_the_figure_as_shown_and_a_sidecar(self, window, tmp_path):
        window.slider.setValue(10)
        window.format_box.setCurrentText('png')
        window.export()
        (figure,) = (tmp_path / 'out').glob('*.png')
        assert Image.open(figure).size == (120, 80)
        assert (tmp_path / 'out' / (figure.name + '.json')).exists()
        assert window.statusBar().currentMessage().startswith('saved')

    def test_second_export_does_not_overwrite(self, window, tmp_path):
        window.format_box.setCurrentText('svg')
        window.export()
        window.export()
        assert len(list((tmp_path / 'out').glob('*.svg'))) == 2

    def test_failed_export_reports_in_the_status_bar(self, window):
        window.format_box.setCurrentText('png')
        window.out_dir = window.sources[0]
        window.export()
        assert window.statusBar().currentMessage().startswith('export failed')
