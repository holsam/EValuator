'''
EValuator: visualise gui window
'''

# Import external dependencies
import numpy
from pathlib import Path
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QLabel, QMainWindow, QPushButton, QRadioButton, QSlider, QVBoxLayout, QWidget
from PySide6.QtCore import Qt

# Import internal EValuator objects
from evaluator.commands.visualise.gui.canvas import SliceCanvas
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

# MainWindow: canvas, layer presets, slice slider and figure export
class MainWindow(QMainWindow):
    # __init__: build widgets (sources are tomogram, labelled and csv paths recorded in exported sidecars)
    def __init__(self, scene: renderutil.Scene, params: VisualiseConfig, *, sources: tuple[Path, Path | None, Path], out_dir: Path, table_name: str) -> None:
        super().__init__()
        self.setWindowTitle(f'EValuator visualise: {(sources[1] or sources[0]).name}')
        self.scene = scene
        self.params = params
        self.sources = sources
        self.out_dir = out_dir
        self.table_name = table_name
        self._cache: dict[tuple[int, renderutil.Layers], numpy.ndarray] = {}
        self.canvas = SliceCanvas()
        self.radios = [QRadioButton(text) for text in PRESETS]
        self.group = QButtonGroup(self)
        for i, radio in enumerate(self.radios):
            self.group.addButton(radio, i)
        # no labelled volume: segmentation presets cannot be drawn
        has_seg = scene.seg is not None
        for i in SEGMENTATION_PRESETS:
            self.radios[i].setEnabled(has_seg)
        self.radios[3 if not has_seg else 2].setChecked(True)
        self.text_box = QCheckBox('Diameter values')
        self.scale_box = QCheckBox('Scale bar')
        self.scale_box.setChecked(scene.voxel_size_nm is not None)
        self.scale_box.setEnabled(scene.voxel_size_nm is not None)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, scene.n_z - 1)
        self.slider.setValue(scene.n_z // 2)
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
        layout.addWidget(self.canvas, 1)
        layout.addWidget(panel)
        root = QWidget()
        root.setLayout(layout)
        self.setCentralWidget(root)
        self.group.idToggled.connect(lambda _id, _on: self.refresh())
        self.text_box.toggled.connect(lambda _on: self.refresh())
        self.scale_box.toggled.connect(lambda _on: self.refresh())
        self.slider.valueChanged.connect(lambda _z: self.refresh())
        self.canvas.z_scrolled.connect(lambda steps: self.slider.setValue(self.slider.value() + steps))
        self.export_button.clicked.connect(self.export)
        for key, action in [(str(i + 1), lambda i=i: self._select(i)) for i in range(len(PRESETS))] + [('Right', lambda: self._step(1)), ('Up', lambda: self._step(1)), ('Left', lambda: self._step(-1)), ('Down', lambda: self._step(-1)), ('E', self.export), ('F', self.canvas.fit)]:
            QShortcut(QKeySequence(key), self, activated=action)
        self.refresh()

    # layers: layers for current controls
    def layers(self) -> renderutil.Layers:
        preset = self.group.checkedId()
        return renderutil.Layers(segmentation=preset in SEGMENTATION_PRESETS, diameters=preset in DIAMETER_PRESETS, diameter_text=preset in DIAMETER_PRESETS and self.text_box.isChecked(), scale_bar=self.scale_box.isChecked())

    # refresh: draw current slice and layers on canvas
    def refresh(self) -> None:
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
        z, layers = self.slider.value(), self.layers()
        fmt = self.format_box.currentText()
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            out = pathutil.checkUniqueFileName(out_dir=self.out_dir, command='visualise', orig_name=mrcutil.mrc_stem(self.sources[0]), vis_out=f'figure-z{z}', fmt=fmt)
            exportutil.export_figure(self.scene, z, layers, self.params, out, tomogram=self.sources[0], labelled=self.sources[1], csv=self.sources[2], table_name=self.table_name)
        except Exception as e:
            self.statusBar().showMessage(f'export failed: {e}', 10000)
            return
        self.statusBar().showMessage(f'saved {out}', 10000)

    # _select: switch to preset index i, ignoring presets that are disabled
    def _select(self, i: int) -> None:
        if self.radios[i].isEnabled():
            self.radios[i].setChecked(True)

    # _step: move the slice slider, clamped to its range by the slider
    def _step(self, steps: int) -> None:
        self.slider.setValue(self.slider.value() + steps)

# run: show the window and block until it closes
def run(scene: renderutil.Scene, params: VisualiseConfig, *, sources: tuple[Path, Path | None, Path], out_dir: Path, table_name: str) -> int:
    app = QApplication.instance() or QApplication([])
    window = MainWindow(scene, params, sources=sources, out_dir=out_dir, table_name=table_name)
    window.resize(1280, 820)
    window.show()
    window.canvas.fit()
    return app.exec()
