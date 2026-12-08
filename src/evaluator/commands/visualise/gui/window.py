'''
EValuator: visualise gui window
'''

# Import external dependencies
import numpy
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future
from functools import partial
from pathlib import Path
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPushButton, QRadioButton, QSlider, QTabWidget, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

# Import internal EValuator objects
from evaluator.commands.visualise.gui.canvas import SliceCanvas
from evaluator.commands.visualise.gui.jobs import Jobs
from evaluator.commands.visualise.gui import sources as sourceutil
from evaluator.commands.visualise.utils import export as exportutil
from evaluator.commands.visualise.utils import render as renderutil
from evaluator.utils import mrc as mrcutil
from evaluator.utils import paths as pathutil
from evaluator.utils.config import VisualiseConfig

# PRESETS: layer sets in toggle order, key 1 to 4 picks one
PRESETS: tuple[str, ...] = ('Raw tomogram', '+ segmentation', '+ segmentation + diameters', 'Raw + diameters')

# SEGMENTATION_PRESETS: presets that need the labelled volume
SEGMENTATION_PRESETS: tuple[int, ...] = (1, 2)

# DIAMETER_PRESETS: presets that draw diameter circles
DIAMETER_PRESETS: tuple[int, ...] = (2, 3)

# CACHE_SIZE: rendered slices kept, the window of slices around the current one is rendered ahead of time
CACHE_SIZE: int = 64

# Loader: open a scene from one source's files and its analyse csv table name
Loader = Callable[[Path, Path | None, Path, str], renderutil.Scene]

# CSV_FILTER: file dialog filter for the analyse csv
CSV_FILTER: str = 'Analyse results (*.csv *.json);;All files (*)'

# _render_slice: draw one slice with its layers, returns RGBA pixels; runs on a worker thread
def _render_slice(scene: renderutil.Scene, key: tuple[int, renderutil.Layers], params: VisualiseConfig) -> numpy.ndarray:
    z, layers = key
    return renderutil.figure_to_array(renderutil.render_slice(scene, z, layers, params))

# MainWindow: sources tab to pick the directory and csv, visualise tab to open tomograms and check diameters
class MainWindow(QMainWindow):
    # __init__: build the tabs; the three inputs prefill the sources tab when given
    def __init__(self, params: VisualiseConfig, *, out_dir: Path, loader: Loader, labelled_dir: Path | None = None, tomogram_dir: Path | None = None, csv: Path | None = None) -> None:
        super().__init__()
        self.setWindowTitle('EValuator visualise')
        self.params = params
        self.out_dir = out_dir
        self.loader = loader
        self.labelled_dir: Path | None = None
        self.tomogram_dir: Path | None = None
        self.csv: Path | None = None
        self.sources: list[sourceutil.Source] = []
        self.current: sourceutil.Source | None = None
        self.scene: renderutil.Scene | None = None
        self.table_name = ''
        # worker threads for loads and renders, results arrive on the Qt thread
        self.jobs = Jobs()
        self.jobs.done.connect(self._on_done)
        self.jobs.failed.connect(self._on_failed)
        # _gen: bumped for every new scene, renders from older scenes are dropped
        self._gen = 0
        # _load_seq: bumped for every load or rescan, loads that were overtaken are dropped
        self._load_seq = 0
        # _cache: rendered RGBA slices, least recently used first
        self._cache: OrderedDict[tuple[int, renderutil.Layers], numpy.ndarray] = OrderedDict()
        # _pending: renders queued or running, by slice key
        self._pending: dict[tuple[int, renderutil.Layers], Future] = {}
        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)
        self._build_sources_tab()
        self._build_visualise_tab()
        self.tabs.addTab(self.sources_page, 'Sources')
        self.tabs.addTab(self.visualise_page, 'Visualise')
        self._apply(None, '')
        if labelled_dir is not None:
            self._set_labelled_dir(labelled_dir)
        if tomogram_dir is not None:
            self._set_tomogram_dir(tomogram_dir)
        if csv is not None:
            self._set_csv(csv)

    # _build_sources_tab: one row each for the labelled directory, tomogram directory and analyse csv, path box with its button to the right
    def _build_sources_tab(self) -> None:
        self.labelled_edit, labelled_row = self._path_row('Choose labelled directory...', self._choose_labelled_dir)
        self.tomogram_edit, tomogram_row = self._path_row('Choose tomogram directory...', self._choose_tomogram_dir)
        self.csv_edit, csv_row = self._path_row('Choose analyse CSV...', self._choose_csv)
        self.summary_label = QLabel('')
        layout = QVBoxLayout()
        for caption, row in (('Labelled directory', labelled_row), ('Tomogram directory', tomogram_row), ('Analyse CSV', csv_row)):
            layout.addWidget(QLabel(caption))
            layout.addLayout(row)
        layout.addWidget(self.summary_label)
        layout.addStretch(1)
        self.sources_page = QWidget()
        self.sources_page.setLayout(layout)

    # _path_row: read-only path box with a button to its right
    def _path_row(self, button_text: str, on_click: Callable[[], None]) -> tuple[QLineEdit, QHBoxLayout]:
        edit = QLineEdit()
        edit.setReadOnly(True)
        edit.setPlaceholderText('none chosen')
        button = QPushButton(button_text)
        button.clicked.connect(on_click)
        row = QHBoxLayout()
        row.addWidget(edit, 1)
        row.addWidget(button)
        return edit, row

    # _build_visualise_tab: tomogram list, canvas, layer presets, slice slider and figure export
    def _build_visualise_tab(self) -> None:
        self.canvas = SliceCanvas()
        self.source_list = QListWidget()
        self.source_list.setFixedWidth(240)
        self.source_list.currentRowChanged.connect(self._open_row)
        self.radios = [QRadioButton(text) for text in PRESETS]
        self.group = QButtonGroup(self)
        for i, radio in enumerate(self.radios):
            self.group.addButton(radio, i)
        self.text_box = QCheckBox('Diameter values')
        self.scale_box = QCheckBox('Scale bar')
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.z_label = QLabel()
        self.format_box = QComboBox()
        self.format_box.addItems(exportutil.FORMATS)
        self.format_box.setCurrentText('pdf')
        self.export_button = QPushButton('Export figure (E)')
        side = QVBoxLayout()
        for widget in (QLabel('Layers (1 to 4)'), *self.radios, self.text_box, self.scale_box, QLabel('Slice (wheel or arrows)'), self.slider, self.z_label, QLabel('Export format'), self.format_box, self.export_button):
            side.addWidget(widget)
        side.addStretch(1)
        panel = QWidget()
        panel.setLayout(side)
        panel.setFixedWidth(220)
        layout = QHBoxLayout()
        layout.addWidget(self.source_list)
        layout.addWidget(self.canvas, 1)
        layout.addWidget(panel)
        self.visualise_page = QWidget()
        self.visualise_page.setLayout(layout)
        self.group.idToggled.connect(lambda _id, _on: self.refresh())
        self.text_box.toggled.connect(lambda _on: self.refresh())
        self.scale_box.toggled.connect(lambda _on: self.refresh())
        self.slider.valueChanged.connect(lambda _z: self.refresh())
        self.canvas.z_scrolled.connect(lambda steps: self.slider.setValue(self.slider.value() + steps))
        self.export_button.clicked.connect(self.export)
        for key, action in [(str(i + 1), lambda i=i: self._select(i)) for i in range(len(PRESETS))] + [('Right', lambda: self._step(1)), ('Up', lambda: self._step(1)), ('Left', lambda: self._step(-1)), ('Down', lambda: self._step(-1)), ('E', self.export), ('F', self.canvas.fit)]:
            QShortcut(QKeySequence(key), self, activated=action)

    # layers: layers for current controls
    def layers(self) -> renderutil.Layers:
        preset = self.group.checkedId()
        return renderutil.Layers(segmentation=preset in SEGMENTATION_PRESETS, diameters=preset in DIAMETER_PRESETS, diameter_text=preset in DIAMETER_PRESETS and self.text_box.isChecked(), scale_bar=self.scale_box.isChecked())

    # refresh: show current slice from cache if rendered, otherwise it appears when its render finishes; neighbours are warmed either way
    def refresh(self) -> None:
        if self.scene is None:
            return
        z, layers = self.slider.value(), self.layers()
        self.z_label.setText(f'z = {z} of {self.scene.n_z - 1}')
        key = (z, layers)
        if key in self._cache:
            self._cache.move_to_end(key)
            self.canvas.set_image(self._cache[key])
        self._prefetch(z, layers)

    # _prefetch: queue renders for the slices nearest z, dropping queued renders that are no longer wanted
    def _prefetch(self, z: int, layers: renderutil.Layers) -> None:
        if self.scene is None:
            return
        # nearest first, so the current slice is rendered before its neighbours
        order = [z]
        for step in range(1, CACHE_SIZE // 2 + 1):
            order.extend(k for k in (z + step, z - step) if 0 <= k < self.scene.n_z)
        wanted = [(k, layers) for k in order[:CACHE_SIZE]]
        wanted_set = set(wanted)
        # running renders cannot be cancelled, they finish and fill the cache
        for key in [k for k in self._pending if k not in wanted_set]:
            if self._pending[key].cancel():
                del self._pending[key]
        for key in wanted:
            if key not in self._cache and key not in self._pending:
                token = ('render', self._gen, key)
                future = self.jobs.submit(self.jobs.render_pool, token, partial(_render_slice, self.scene, key, self.params))
                # a render that already finished has delivered its result, so it is not kept as pending
                if not future.done():
                    self._pending[key] = future

    # _current_key: key of the slice on screen, None until a tomogram is open
    def _current_key(self) -> tuple[int, renderutil.Layers] | None:
        if self.scene is None:
            return None
        return (self.slider.value(), self.layers())

    # _on_done: a render or load finished on the Qt thread, results from superseded scenes or loads are dropped
    def _on_done(self, token: tuple, result: object) -> None:
        if token[0] == 'load':
            _, seq, source = token
            if seq == self._load_seq:
                self._end_load()
                self.current = source
                self._apply(result, source.name)
                self.statusBar().showMessage(f'loaded {source.tomogram.name}', 5000)
            return
        _, gen, key = token
        if gen != self._gen:
            return
        self._pending.pop(key, None)
        self._cache[key] = result
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        if key == self._current_key():
            self.canvas.set_image(result)

    # _on_failed: a load or render raised, the error goes to the status bar and the current tomogram stays open
    def _on_failed(self, token: tuple, message: str) -> None:
        if token[0] == 'load':
            if token[1] == self._load_seq:
                self._end_load()
                self.statusBar().showMessage(f'load failed: {message}', 10000)
            return
        _, gen, key = token
        if gen == self._gen:
            self._pending.pop(key, None)
            self.statusBar().showMessage(f'render failed: {message}', 10000)

    # _end_load: the tomogram list is usable again
    def _end_load(self) -> None:
        self.source_list.setEnabled(True)

    # export: write figure as shown, offscreen at export resolution, with its sidecar
    def export(self) -> None:
        if self.scene is None or self.current is None or self.csv is None:
            self.statusBar().showMessage('open a tomogram first', 10000)
            return
        z, layers = self.slider.value(), self.layers()
        fmt = self.format_box.currentText()
        current = self.current
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            out = pathutil.checkUniqueFileName(out_dir=self.out_dir, command='visualise', orig_name=mrcutil.mrc_stem(current.tomogram), vis_out=f'figure-z{z}', fmt=fmt)
            exportutil.export_figure(self.scene, z, layers, self.params, out, tomogram=current.tomogram, labelled=current.labelled, csv=self.csv, table_name=self.table_name)
        except Exception as e:
            self.statusBar().showMessage(f'export failed: {e}', 10000)
            return
        self.statusBar().showMessage(f'saved {out}', 10000)

    # _choose_labelled_dir: pick the directory holding labelled volumes
    def _choose_labelled_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, 'Choose labelled directory', '')
        if path:
            self._set_labelled_dir(Path(path))

    # _choose_tomogram_dir: pick the directory holding unlabelled tomograms
    def _choose_tomogram_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, 'Choose tomogram directory', '')
        if path:
            self._set_tomogram_dir(Path(path))

    # _choose_csv: pick the analyse csv
    def _choose_csv(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, 'Open analyse CSV', '', CSV_FILTER)
        if path:
            self._set_csv(Path(path))

    # _set_labelled_dir: use this labelled directory and rebuild the tomogram list
    def _set_labelled_dir(self, path: Path) -> None:
        self.labelled_dir = path
        self.labelled_edit.setText(str(path))
        self._rescan()

    # _set_tomogram_dir: use this tomogram directory and rebuild the tomogram list
    def _set_tomogram_dir(self, path: Path) -> None:
        self.tomogram_dir = path
        self.tomogram_edit.setText(str(path))
        self._rescan()

    # _set_csv: use this analyse csv and rebuild the tomogram list
    def _set_csv(self, path: Path) -> None:
        self.csv = path
        self.csv_edit.setText(str(path))
        self._rescan()

    # _rescan: list the csv's tomograms, found under the chosen directories
    def _rescan(self) -> None:
        # no row change signals while the list is rebuilt, or the first row would open on its own
        self.source_list.blockSignals(True)
        self.source_list.clear()
        self.sources = []
        if self.csv is not None:
            try:
                self.sources = sourceutil.list_sources(self.csv, self.labelled_dir, self.tomogram_dir)
            except Exception as e:
                self.statusBar().showMessage(f'could not read csv: {e}', 10000)
        for source in self.sources:
            item = QListWidgetItem(source.name if source.tomogram else f'{source.name}  (no tomogram found)')
            if source.tomogram is None:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.source_list.addItem(item)
        self.source_list.blockSignals(False)
        found = sum(s.tomogram is not None for s in self.sources)
        labelled = sum(s.labelled is not None for s in self.sources)
        self.summary_label.setText(f'{len(self.sources)} tomograms in csv, {found} with a tomogram, {labelled} with a labelled file' if self.sources else 'choose the analyse csv and both directories')
        self.current = None
        # an in-flight load is now stale: its result is dropped when it arrives
        self._load_seq += 1
        self._end_load()
        self._apply(None, '')

    # _open_row: load the tomogram at row of the list in the background, the current one stays open until it arrives
    def _open_row(self, row: int) -> None:
        if row < 0 or row >= len(self.sources) or self.csv is None:
            return
        source = self.sources[row]
        if source.tomogram is None:
            return
        self._load_seq += 1
        # the list is locked while loading, so a second load cannot start before this one finishes
        self.source_list.setEnabled(False)
        self.statusBar().showMessage(f'loading {source.tomogram.name}...')
        load = partial(self.loader, source.tomogram, source.labelled, self.csv, source.name)
        self.jobs.submit(self.jobs.load_pool, ('load', self._load_seq, source), load)

    # _apply: take a new scene (or none) and set every visualise control to match it, renders for the old scene are dropped
    def _apply(self, scene: renderutil.Scene | None, table_name: str) -> None:
        self.scene, self.table_name = scene, table_name
        self._gen += 1
        for future in self._pending.values():
            future.cancel()
        self._pending = {}
        self._cache = OrderedDict()
        loaded = scene is not None
        has_seg = loaded and scene.seg is not None
        has_voxel = loaded and scene.voxel_size_nm is not None
        # no labelled volume: segmentation presets cannot be drawn
        for i in SEGMENTATION_PRESETS:
            self.radios[i].setEnabled(has_seg)
        for widget in (self.radios[0], self.radios[3], self.text_box, self.slider, self.format_box, self.export_button):
            widget.setEnabled(loaded)
        self.scale_box.setEnabled(has_voxel)
        self.scale_box.setChecked(has_voxel)
        if loaded:
            self.slider.setRange(0, scene.n_z - 1)
            self.slider.setValue(scene.n_z // 2)
            self.radios[2 if has_seg else 3].setChecked(True)
        else:
            self.z_label.setText('open a tomogram from the list')
        self.setWindowTitle(f'EValuator visualise: {self.current.tomogram.name}' if loaded and self.current else 'EValuator visualise')
        self.refresh()

    # _select: switch to preset index i, ignoring presets that are disabled
    def _select(self, i: int) -> None:
        if self.radios[i].isEnabled():
            self.radios[i].setChecked(True)

    # _step: move the slice slider, clamped to its range by the slider
    def _step(self, steps: int) -> None:
        self.slider.setValue(self.slider.value() + steps)

    # closeEvent: drop queued work when the window closes, a running load or render finishes first
    def closeEvent(self, event: QCloseEvent) -> None:
        self.jobs.shutdown()
        super().closeEvent(event)

# run: show the window and block until it closes
def run(params: VisualiseConfig, *, out_dir: Path, loader: Loader, labelled_dir: Path | None, tomogram_dir: Path | None, csv: Path | None) -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(params, out_dir=out_dir, loader=loader, labelled_dir=labelled_dir, tomogram_dir=tomogram_dir, csv=csv)
    window.resize(1280, 820)
    window.show()
    window.canvas.fit()
    return app.exec()
