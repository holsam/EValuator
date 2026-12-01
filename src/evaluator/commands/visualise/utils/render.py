'''
EValuator: slice renderer shared by visualise batch commands and gui
'''

# Import external dependencies
import numpy, pandas
from dataclasses import dataclass
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Circle
from pathlib import Path
from scipy import ndimage

# Import internal EValuator objects
from evaluator.commands.visualise.utils import display as displayutil
from evaluator.utils.settings import lg

# FIG_WIDTH_IN: fixed figure width so font sizes and line widths look the same for every tomogram
FIG_WIDTH_IN: float = 6.0

# CENTROID_COLUMNS: analyse table columns holding each component's centroid in voxels (z, y, x)
CENTROID_COLUMNS: tuple[str, str, str] = ('centroid_z_vox', 'centroid_y_vox', 'centroid_x_vox')

# _OVERLAYS: segmentation overlay drawers by style name
_OVERLAYS = {
    'both': displayutil.overlayBoth,
    'filled': displayutil.overlayFilled,
    'outlined': displayutil.overlayOutlined,
}

# Layers: which layers are drawn over the raw tomogram slice
@dataclass(frozen=True)
class Layers:
    segmentation: bool = False
    diameters: bool = False
    # append the diameter to the component number on each circle
    diameter_text: bool = False

# Component: one analysed vesicle as the diameter overlay needs it
@dataclass(frozen=True)
class Component:
    label: int
    # (z, y, x) in voxels, voxel centres on integer coordinates
    centroid: tuple[float, float, float]
    diameter_vox: float
    # diameter as stored in the analyse table, in the unit below
    diameter: float
    unit: str
    # True when the analyse QC flagged the component as not vesicle-like
    flagged: bool

# Scene: everything needed to draw any slice of one tomogram
@dataclass(frozen=True)
class Scene:
    tomo: numpy.ndarray
    # None when no labelled volume is given; only the diameters layer can then be drawn
    seg: numpy.ndarray | None
    components: list[Component]
    colours: dict[int, tuple]
    voxel_size_nm: float | None

    # n_z: number of slices
    @property
    def n_z(self) -> int:
        return self.tomo.shape[0]

# slice_radius: radius in voxels of the component's sphere on slice z, None once the slice is outside the sphere
def slice_radius(component: Component, z: float) -> float | None:
    radius = component.diameter_vox / 2
    dz = z - component.centroid[0]
    if abs(dz) >= radius:
        return None
    return float(numpy.sqrt(radius ** 2 - dz ** 2))

# read_table: rows of an analyse CSV that belong to one labelled file
def read_table(csv_path: Path, labelled_name: str) -> pandas.DataFrame:
    table = pandas.read_csv(csv_path)
    missing = {'tomogram', 'label'} - set(table.columns)
    if missing:
        raise ValueError(f'{csv_path.name!r} is missing columns {sorted(missing)!r}')
    rows = table[table['tomogram'] == labelled_name]
    if rows.empty:
        raise ValueError(f'no rows for {labelled_name!r} in {csv_path.name!r}')
    return rows

# load_components: components with centroids and diameters from the analyse table (centroids come from the table when present, else from the labelled volume)
def load_components(labelled: numpy.ndarray | None, table: pandas.DataFrame, voxel_size_nm: float | None, *, diameter_column: str) -> list[Component]:
    if diameter_column not in table.columns:
        raise ValueError(f'diameter column {diameter_column!r} not in analyse table, available: {sorted(table.columns)!r}')
    has_centroids = all(c in table.columns for c in CENTROID_COLUMNS)
    if not has_centroids and labelled is None:
        raise ValueError('no centroid columns in the analyse table and no labelled volume to compute them from')
    boxes = None if has_centroids else ndimage.find_objects(labelled.astype(numpy.int32))
    components: list[Component] = []
    for row in table.to_dict('records'):
        label = int(row['label'])
        if has_centroids:
            centroid = tuple(float(row[c]) for c in CENTROID_COLUMNS)
        else:
            box = boxes[label - 1] if 0 < label <= len(boxes) else None
            if box is None:
                lg.warning(f'label {label} is in the analyse table but not in the labelled volume, no circle drawn')
                continue
            # mean position of the voxels, near the centre of a closed shell
            centroid = tuple(float(c) for c in numpy.argwhere(labelled[box] == label).mean(axis=0) + [s.start for s in box])
        unit = str(row.get('measurement_units', 'nm'))
        vox_nm = voxel_size_nm or row.get('voxel_size_nm')
        # a missing voxel size reads back from the csv as nan
        if unit == 'nm' and not (vox_nm and vox_nm == vox_nm):
            raise ValueError(f'label {label}: diameter is in nm but no voxel size is in the MRC header or the table')
        scale = float(vox_nm) if unit == 'nm' else 1.0
        diameter = float(row[diameter_column])
        flagged = not bool(row.get('is_vesicle_like', True))
        components.append(Component(label, centroid, diameter / scale, diameter, unit, flagged))
    return components

# make_scene: bundle volumes, components and colours
def make_scene(tomo: numpy.ndarray, labelled: numpy.ndarray | None, table: pandas.DataFrame, voxel_size_nm: float | None, params) -> Scene:
    seg = None if labelled is None else labelled.astype(numpy.int32)
    if seg is not None and tomo.shape != seg.shape:
        raise ValueError(f'tomogram shape {tomo.shape} and labelled volume shape {seg.shape} do not match')
    components = load_components(seg, table, voxel_size_nm, diameter_column=params.diameter_column)
    colours = displayutil.assignLabelColours({int(l) for l in table['label']}, params)
    return Scene(tomo, seg, components, colours, voxel_size_nm)

# draw_slice: draw one slice and its layers onto an axes, replacing what it held
def draw_slice(ax: Axes, scene: Scene, z: int, layers: Layers, params) -> None:
    if not 0 <= z < scene.n_z:
        raise ValueError(f'slice {z} is out of range for {scene.n_z} slices (0 to {scene.n_z - 1})')
    if layers.segmentation and scene.seg is None:
        raise ValueError('segmentation layer needs a labelled volume')
    ny, nx = scene.tomo.shape[1:]
    ax.clear()
    ax.imshow(displayutil.normaliseArray(scene.tomo[z]), cmap='gray', interpolation='nearest', vmin=0, vmax=1)
    if layers.segmentation:
        overlay = _OVERLAYS.get(params.overlay_style)
        if overlay is None:
            raise ValueError(f'unknown overlay style {params.overlay_style!r}')
        # circles carry the numbers when diameters are on
        overlay(ax, scene.seg[z], set(scene.colours), scene.colours, params, show_labels=not layers.diameters)
    if layers.diameters:
        _draw_diameters(ax, scene, z, layers, params)
    ax.text(4, 4, f'z={z}', color='yellow', fontsize=params.label_fontsize, va='top', ha='left')
    # patches and markers can widen the view, so pin it to the image
    ax.set_xlim(-0.5, nx - 0.5)
    ax.set_ylim(ny - 0.5, -0.5)
    ax.axis('off')

# render_slice: a black-background figure of one slice at native pixel size, one image pixel per figure pixel
def render_slice(scene: Scene, z: int, layers: Layers, params, *, dpi: float | None = None) -> Figure:
    ny, nx = scene.tomo.shape[1:]
    fig = Figure(figsize=(FIG_WIDTH_IN, FIG_WIDTH_IN * ny / nx), dpi=dpi or nx / FIG_WIDTH_IN, facecolor='black')
    FigureCanvasAgg(fig)
    draw_slice(fig.add_axes((0, 0, 1, 1)), scene, z, layers, params)
    return fig

# figure_to_array: RGBA pixels of a figure made by render_slice
def figure_to_array(fig: Figure) -> numpy.ndarray:
    fig.canvas.draw()
    return numpy.asarray(fig.canvas.buffer_rgba()).copy()

# _draw_diameters: circle per component whose sphere crosses this slice, with centroid mark and label
def _draw_diameters(ax: Axes, scene: Scene, z: int, layers: Layers, params) -> None:
    for c in scene.components:
        r = slice_radius(c, z)
        if r is None:
            continue
        _, cy, cx = c.centroid
        colour = scene.colours.get(c.label, 'white')
        # dashed circle for a component the analyse QC flagged
        ax.add_patch(Circle((cx, cy), r, fill=False, edgecolor=colour, linewidth=params.contour_linewidth, linestyle='--' if c.flagged else '-'))
        ax.plot(cx, cy, '+', color=colour, markersize=params.label_fontsize, markeredgewidth=params.contour_linewidth)
        text = f'{c.label}: {c.diameter:.0f} {c.unit}' if layers.diameter_text else str(c.label)
        ax.text(cx, cy - r, text, color=colour, fontsize=params.label_fontsize, ha='center', va='bottom', fontweight='bold')
