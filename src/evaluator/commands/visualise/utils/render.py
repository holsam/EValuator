'''
EValuator: slice renderer shared by visualise batch commands and gui
'''

# Import external dependencies
import math, numpy, pandas
import matplotlib.animation as animation
from dataclasses import dataclass
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.patches import Circle
from pathlib import Path
from scipy import ndimage

# Import internal EValuator objects
from evaluator.commands.visualise.utils import display as displayutil
from evaluator.utils import results as resultsutil
from evaluator.utils.settings import lg
from evaluator.utils.stems import tomo_stem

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
    # needs a voxel size, skipped with a warning without one
    scale_bar: bool = False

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

# read_table: rows of analyse results (a results file, or a directory of per-tomogram files) that belong to one labelled file, with fitted diameter from model results attached when given
def read_table(path: Path, labelled_name: str, model: Path | None = None) -> pandas.DataFrame:
    table = resultsutil.load_results(path, 'analyse', stem=tomo_stem(labelled_name))
    if table.empty:
        raise ValueError(f'no rows for {labelled_name!r} in {path.name!r}')
    missing = {'tomogram', 'label'} - set(table.columns)
    if missing:
        raise ValueError(f'{path.name!r} is missing columns {sorted(missing)!r}')
    rows = table[table['tomogram'] == labelled_name]
    if rows.empty:
        raise ValueError(f'no rows for {labelled_name!r} in {path.name!r}')
    if model is not None:
        fitted = resultsutil.load_results(model, 'model', stem=tomo_stem(labelled_name))
        if fitted.empty:
            raise ValueError(f'no model rows for {labelled_name!r} in {model.name!r}')
        rows = resultsutil.attach_fitted_diameter(rows, fitted)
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
        diameter = float(row[diameter_column])
        if not numpy.isfinite(diameter):
            lg.warning(f'label {label} has no {diameter_column!r} value (for model diameters: an unreliable or missing fit), no circle drawn')
            continue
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
    if layers.scale_bar:
        _draw_scale_bar(ax, nx, ny, scene.voxel_size_nm, params)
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

# nice_bar_nm: longest 1, 2 or 5 times a power of ten that fits within a target length in nm
def nice_bar_nm(target_nm: float) -> float:
    decade = 10 ** math.floor(math.log10(target_nm))
    return max(m * decade for m in (1, 2, 5) if m * decade <= target_nm)

# tile_slices: panel of evenly spaced slices with a shared legend
def tile_slices(scene: Scene, layers: Layers, n_slices: int, out_path: Path, seg_name: str, params) -> None:
    indices = numpy.linspace(0, scene.n_z - 1, n_slices, dtype=int)
    n_cols = math.ceil(math.sqrt(n_slices))
    n_rows = math.ceil(n_slices / n_cols)
    fig = Figure(figsize=(3 * n_cols, 3 * n_rows), facecolor='black')
    FigureCanvasAgg(fig)
    axes = fig.subplots(n_rows, n_cols, squeeze=False).flatten()
    for ax, z in zip(axes, indices):
        draw_slice(ax, scene, int(z), layers, params)
    # blank the spare tiles
    for ax in axes[len(indices):]:
        ax.axis('off')
    patches = displayutil.buildLegendPatches(set(scene.colours), scene.colours)
    if patches:
        fig.legend(handles=patches, loc='lower center', ncol=min(len(patches), 10), fontsize=6, framealpha=0.5, facecolor='black', labelcolor='white', bbox_to_anchor=(0.5, -0.02))
    fig.suptitle(seg_name, color='white', fontsize=9, y=1.005)
    fig.tight_layout(pad=0.3)
    fig.savefig(out_path, dpi=params.figure_dpi, bbox_inches='tight', facecolor='black')

# single_slice: one slice with a legend and title
def single_slice(scene: Scene, z: int, layers: Layers, out_path: Path, seg_name: str, params) -> None:
    fig = Figure(figsize=(8, 8), facecolor='black')
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    draw_slice(ax, scene, z, layers, params)
    patches = displayutil.buildLegendPatches(set(scene.colours), scene.colours)
    if patches:
        ax.legend(handles=patches, loc='lower right', fontsize=7, framealpha=0.5, facecolor='black', labelcolor='white')
    ax.set_title(f'{seg_name}  |  z={z}', color='white', fontsize=9)
    fig.tight_layout(pad=0.3)
    fig.savefig(out_path, dpi=params.figure_dpi, bbox_inches='tight', facecolor='black')

# slice_movie: every slice in turn, mp4 when out_path ends in .mp4 and ffmpeg is present, else gif
def slice_movie(scene: Scene, layers: Layers, out_path: Path, seg_name: str, params) -> None:
    fig = Figure(figsize=(6, 6.5), facecolor='black')
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    patches = displayutil.buildLegendPatches(set(scene.colours), scene.colours)
    if patches:
        fig.legend(handles=patches, loc='lower center', fontsize=7, framealpha=0.5, facecolor='black', labelcolor='white', bbox_to_anchor=(0.5, -0.02), ncol=min(len(patches), 10))
        fig.tight_layout(pad=0.3)
    anim = animation.FuncAnimation(fig, lambda z: draw_slice(ax, scene, z, layers, params), frames=scene.n_z, interval=1000.0 / params.fps, blit=False)
    if out_path.suffix == '.mp4':
        writer, dpi = animation.FFMpegWriter(fps=params.fps, metadata={'title': out_path.stem}, bitrate=1800), 150
    else:
        writer, dpi = animation.PillowWriter(fps=params.fps), 100
    try:
        anim.save(str(out_path), writer=writer, dpi=dpi)
    except Exception as e:
        raise RuntimeError(f'error writing {out_path.name!r}: {e}')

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

# _draw_scale_bar: bar about a fifth of the image width, bottom left, labelled in nm
def _draw_scale_bar(ax: Axes, nx: int, ny: int, voxel_size_nm: float | None, params) -> None:
    if not voxel_size_nm:
        lg.warning('no voxel size in the MRC header, scale bar not drawn')
        return
    length_nm = nice_bar_nm(0.2 * nx * voxel_size_nm)
    length = length_nm / voxel_size_nm
    x0, y = 0.04 * nx, 0.95 * ny
    # twice the overlay line width so the bar stays readable
    ax.plot([x0, x0 + length], [y, y], color='white', linewidth=2 * params.contour_linewidth, solid_capstyle='butt')
    ax.text(x0 + length / 2, y - 0.01 * ny, f'{length_nm:g} nm', color='white', fontsize=params.label_fontsize, ha='center', va='bottom')
