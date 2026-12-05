'''
EValuator: visualise gui window
'''

# Import external dependencies
import numpy
from collections.abc import Callable
from pathlib import Path
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPushButton, QRadioButton, QSlider, QTabWidget, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

# Import internal EValuator objects
from evaluator.commands.visualise.gui.canvas import SliceCanvas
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

# CACHE_SIZE: rendered slices kept so scrolling back is instant
CACHE_SIZE: int = 64

# Loader: open a scene from one source's files and its analyse csv table name
Loader = Callable[[Path, Path | None, Path, str], renderutil.Scene]

# CSV_FILTER: file dialog filter for the analyse csv
CSV_FILTER: str = 'Analyse results (*.csv *.json);;All files (*)'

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
        self._cache: dict[tuple[int, renderutil.Layers], numpy.ndarray] = {}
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

    # refresh: draw current slice and layers on canvas, nothing until a tomogram is open
    def refresh(self) -> None:
        if self.scene is None:
            return
        z, layers = self.slider.value(), self.layers()
        key = (z, layers)
        if key not in self._cache:
            if len(self._cache) >= CACHE_SIZE:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = renderutil.figure_to_array(renderutil.render_slice(self.scene, z, layers, self.params))
        self.canvas.set_image(self._cache[key])
        self.z_label.setText(f'z = {z} of {self.scene.n_z - 1}')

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
        self._apply(None, '')

    # _open_row: open the tomogram at row of the list, keeping the current one if the load fails
    def _open_row(self, row: int) -> None:
        if row < 0 or row >= len(self.sources) or self.csv is None:
            return
        source = self.sources[row]
        if source.tomogram is None:
            return
        try:
            scene = self.loader(source.tomogram, source.labelled, self.csv, source.name)
        except Exception as e:
            self.statusBar().showMessage(f'load failed: {e}', 10000)
            return
        self.current = source
        self._apply(scene, source.name)
        self.statusBar().showMessage(f'loaded {source.tomogram.name}', 5000)

    # _apply: take a new scene (or none) and set every visualise control to match it
    def _apply(self, scene: renderutil.Scene | None, table_name: str) -> None:
        self.scene, self.table_name = scene, table_name
        self._cache = {}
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

# run: show the window and block until it closes
def run(params: VisualiseConfig, *, out_dir: Path, loader: Loader, labelled_dir: Path | None, tomogram_dir: Path | None, csv: Path | None) -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(params, out_dir=out_dir, loader=loader, labelled_dir=labelled_dir, tomogram_dir=tomogram_dir, csv=csv)
    window.resize(1280, 820)
    window.show()
    window.canvas.fit()
    return app.exec()
