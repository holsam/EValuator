'''
EValuator: unit tests for visualise gui, run offscreen
'''

# Import external dependencies
import os, pandas, pytest, time
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PySide6')
from functools import partial
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

# Import internal EValuator objects
from evaluator.commands.visualise.gui import sources as sourceutil
from evaluator.commands.visualise.gui.window import MainWindow
from evaluator.commands.visualise.utils import render as renderutil
from evaluator.commands.visualise.visualise import _open_scene
from evaluator.utils import io as ioutil
from export_unit_test import PARAMS, write_inputs

# app: one QApplication for the session
@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])

# make_window: window with the labelled, tomogram and csv inputs chosen one by one, as the user would
def make_window(tmp_path, *, with_labelled: bool = True) -> MainWindow:
    tomogram, labelled, csv = write_inputs(tmp_path, labelled_name='tomo_labelled.mrc')
    labelled_dir, tomogram_dir = tmp_path / 'labelled', tmp_path / 'tomograms'
    labelled_dir.mkdir()
    tomogram_dir.mkdir()
    tomogram.rename(tomogram_dir / tomogram.name)
    labelled.rename(labelled_dir / labelled.name)
    if not with_labelled:
        (labelled_dir / labelled.name).unlink()
        # without the labelled volume the table must carry the centroids
        table = pandas.read_csv(csv)
        table[['centroid_z_vox', 'centroid_y_vox', 'centroid_x_vox']] = [10.0, 20.0, 30.0]
        table.to_csv(csv, index=False)
    window = MainWindow(PARAMS, out_dir=tmp_path / 'out', loader=partial(_open_scene, params=PARAMS))
    window._set_labelled_dir(labelled_dir)
    window._set_tomogram_dir(tomogram_dir)
    window._set_csv(csv)
    return window

# settle: run the Qt event loop until background loads and renders have landed, the list is unlocked and nothing is pending
def settle(window: MainWindow, timeout: float = 30.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        QApplication.processEvents()
        if window.source_list.isEnabled() and not window._pending:
            return
        time.sleep(0.005)
    raise TimeoutError('background work did not settle')

# open_first: select the first tomogram in the visualise list and wait for it to open
def open_first(window: MainWindow) -> None:
    window.source_list.setCurrentRow(0)
    settle(window)

# window: gui over one tomogram in a source directory, opened
@pytest.fixture
def window(app, tmp_path):
    window = make_window(tmp_path)
    open_first(window)
    return window

# Define source discovery tests
class TestSources:
    def test_finds_labelled_and_unlabelled_tomograms_in_their_own_directories(self, tmp_path):
        (tmp_path / 'labelled').mkdir()
        (tmp_path / 'tomograms' / 'nested').mkdir(parents=True)
        _, labelled, csv = write_inputs(tmp_path, labelled_name='tomo_labelled.mrc')
        labelled.rename(tmp_path / 'labelled' / labelled.name)
        (tmp_path / 'tomo.mrc').rename(tmp_path / 'tomograms' / 'nested' / 'tomo.mrc')
        (source,) = sourceutil.list_sources(csv, tmp_path / 'labelled', tmp_path / 'tomograms')
        assert source.name == 'tomo_labelled.mrc'
        assert source.labelled == tmp_path / 'labelled' / 'tomo_labelled.mrc'
        assert source.tomogram == tmp_path / 'tomograms' / 'nested' / 'tomo.mrc'

    def test_a_directory_not_chosen_gives_no_file_of_that_kind(self, tmp_path):
        _, _, csv = write_inputs(tmp_path, labelled_name='tomo_labelled.mrc')
        (source,) = sourceutil.list_sources(csv, None, tmp_path)
        assert source.labelled is None and source.tomogram == tmp_path / 'tomo.mrc'

    def test_missing_tomogram_is_none(self, tmp_path):
        _, labelled, csv = write_inputs(tmp_path, labelled_name='other_labelled.mrc')
        labelled.unlink()
        (source,) = sourceutil.list_sources(csv, None, None)
        assert source.tomogram is None and source.labelled is None

    def test_name_without_labelled_suffix_has_no_tomogram(self, tmp_path):
        _, _, csv = write_inputs(tmp_path, labelled_name='lab.mrc')
        (source,) = sourceutil.list_sources(csv, tmp_path, None)
        assert source.labelled == tmp_path / 'lab.mrc' and source.tomogram is None

    def test_lists_tomograms_from_a_directory_of_per_tomogram_files(self, tmp_path):
        for name in ('a', 'b'):
            ioutil.write_results([{'tomogram': f'{name}_labelled.mrc', 'label': 1}], {}, tmp_path / f'{name}_labelled_analyse_results', 'json')
        sources = sourceutil.list_sources(tmp_path, None, None)
        assert [s.name for s in sources] == ['a_labelled.mrc', 'b_labelled.mrc']

# Define sources tab tests
class TestSourcesTab:
    def test_list_has_one_row_per_csv_tomogram(self, window):
        assert window.source_list.count() == 1
        assert window.summary_label.text() == '1 tomograms in csv, 1 with a tomogram, 1 with a labelled file'

    def test_nothing_listed_until_the_csv_is_chosen(self, app, tmp_path):
        window = MainWindow(PARAMS, out_dir=tmp_path / 'out', loader=partial(_open_scene, params=PARAMS))
        window._set_tomogram_dir(tmp_path)
        assert window.source_list.count() == 0

    def test_source_without_tomogram_is_disabled(self, app, tmp_path):
        _, labelled, csv = write_inputs(tmp_path, labelled_name='other_labelled.mrc')
        (tmp_path / 'tomo.mrc').unlink()
        window = MainWindow(PARAMS, out_dir=tmp_path / 'out', loader=partial(_open_scene, params=PARAMS))
        window._set_labelled_dir(tmp_path)
        window._set_csv(csv)
        assert not window.source_list.item(0).flags() & Qt.ItemFlag.ItemIsEnabled
        assert 'no tomogram found' in window.source_list.item(0).text()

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

    def test_prefetch_warms_slices_around_the_current_one(self, window):
        layers = window.layers()
        assert {(9, layers), (10, layers), (11, layers)} <= set(window._cache)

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
        settle(window)
        assert len(window._cache) <= 64

# Define opening and no-labelled-volume tests
class TestOpening:
    def test_overtaken_load_is_dropped(self, app, tmp_path):
        window = make_window(tmp_path)
        window.source_list.setCurrentRow(0)
        # a rescan while the load is running makes its result stale
        window._rescan()
        settle(window)
        assert window.scene is None and window.current is None

    def test_nothing_is_drawn_until_a_tomogram_is_opened(self, app, tmp_path):
        window = make_window(tmp_path)
        assert window.scene is None and not window.slider.isEnabled() and not window.export_button.isEnabled()
        window.export()
        assert window.statusBar().currentMessage() == 'open a tomogram first'

    def test_segmentation_presets_are_disabled_without_labelled_volume(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        open_first(window)
        assert not window.radios[1].isEnabled() and not window.radios[2].isEnabled()
        assert window.layers() == renderutil.Layers(segmentation=False, diameters=True, diameter_text=False, scale_bar=True)

    def test_disabled_preset_key_is_ignored(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        open_first(window)
        window._select(1)
        assert window.group.checkedId() == 3

    def test_failed_load_keeps_the_previous_tomogram(self, window):
        def broken(*args):
            raise ValueError('bad csv')
        window.loader = broken
        window._open_row(0)
        settle(window)
        assert window.current is not None and window.current.name == 'tomo_labelled.mrc'
        assert window.statusBar().currentMessage().startswith('load failed')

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

    def test_raw_with_diameters_export_writes_a_figure(self, app, tmp_path):
        window = make_window(tmp_path, with_labelled=False)
        open_first(window)
        window.format_box.setCurrentText('png')
        window.export()
        assert len(list((tmp_path / 'out').glob('*.png'))) == 1

    def test_second_export_does_not_overwrite(self, window, tmp_path):
        window.format_box.setCurrentText('svg')
        window.export()
        window.export()
        assert len(list((tmp_path / 'out').glob('*.svg'))) == 2

    def test_failed_export_reports_in_the_status_bar(self, window):
        window.format_box.setCurrentText('png')
        window.out_dir = window.current.tomogram
        window.export()
        assert window.statusBar().currentMessage().startswith('export failed')

# Define raw tomogram naming tests
class TestRawTomogramNames:
    def test_segmentation_name_with_extra_parts_matches_its_raw_tomogram(self, tmp_path):
        raw = 'nt39080-24_raw2_Position_18_stack_Vol'
        tomograms = tmp_path / 'tomograms'
        tomograms.mkdir()
        (tomograms / f'{raw}.mrc').touch()
        (tomograms / 'nt39080-24_raw2_Position_18_stack.mrc').touch()
        csv = tmp_path / 'results.csv'
        pandas.DataFrame({'tomogram': [f'{raw}.denoised_segmented_labelled.mrc'], 'label': [1]}).to_csv(csv, index=False)
        (source,) = sourceutil.list_sources(csv, None, tomograms)
        assert source.tomogram == tomograms / f'{raw}.mrc'
