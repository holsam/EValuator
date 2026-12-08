'''
=======================================
EValuator: TOMOGRAM VISUALISER
=======================================
'''
# ====================
# Import external dependencies
# ====================
import matplotlib, numpy
import matplotlib.pyplot as plt
import matplotlib.animation as animation
from functools import partial
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
from pathlib import Path
from rich import print
from skimage import measure
matplotlib.use("Agg")

# ====================
# Import EValuator utilities
# ====================
from evaluator.utils import batch as batchutil
from evaluator.utils import config as confutil
from evaluator.utils.settings import lg
from evaluator.utils import mrc as mrcutil
from evaluator.utils import paths as pathutil
from evaluator.commands.visualise.utils import export as exportutil
from evaluator.commands.visualise.utils import render as renderutil


def generate_movie(input, output, **overrides):
    '''
    Generate a Z-stack movie from an MRC file or directory of MRC files
    '''
    # Load configuration file
    lg.debug(f"visualise movie | Loading configuration file...")
    config, evaluator_dir = confutil.load_config(output)
    # If CLI overrides provided:
    lg.debug(f"visualise movie | Setting run parameters...")
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.visualise.model_copy(update=updates)
    # Validate input files
    lg.debug(f"visualise movie | Resolving input MRC file(s)...")
    mrc_files = batchutil.resolve_mrc_inputs(input)
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "visualise")
    confutil.write_params(params, out_dir)
    worker = partial(_movie_worker, out_dir=out_dir, params=params)
    batchutil.run_batch(mrc_files, worker=worker, desc="MRC files processed", max_workers=params.max_workers)

def _movie_worker(mrc_path: Path, out_dir: Path, params) -> None:
    mrc_data, voxel_size_nm = mrcutil.readMRCFile(mrc_path)
    is_mask = isMask(mrc_data)
    writers = animation.writers.list()
    fmt = "mp4" if "ffmpeg" in writers else "gif"
    out_file_mov = pathutil.checkUniqueFileName(out_dir=out_dir, command="visualise", orig_name=mrcutil.mrc_stem(mrc_path), vis_out="Zstack-movie", fmt=fmt)
    createMovie(data=mrc_data, out_path=out_file_mov, fps=params.fps, is_mask=is_mask, voxel_size_nm=voxel_size_nm)
    printVisualiseSummary(mrc_data, is_mask, voxel_size_nm, out_path_mov=out_file_mov, out_path_iso=None)

def generate_isometric_view(input, output, **overrides):
    '''
    Generate an isometric surface render from an MRC file
    '''
    # Load configuration file
    lg.debug(f"visualise isoview | Loading configuration file...")
    config, evaluator_dir = confutil.load_config(output)
    # If CLI overrides provided:
    lg.debug(f"visualise isoview | Setting run parameters...")
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.visualise.model_copy(update=updates)
    # Validate input files
    lg.debug(f"visualise isoview | Resolving input MRC file(s)...")
    mrc_files = batchutil.resolve_mrc_inputs(input)
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "visualise")
    confutil.write_params(params, out_dir)
    worker = partial(_isoview_worker, out_dir=out_dir, params=params)
    batchutil.run_batch(mrc_files, worker=worker, desc="MRC files processed", max_workers=params.max_workers)


def _isoview_worker(mrc_path: Path, out_dir: Path, params) -> None:
    mrc_data, voxel_size_nm = mrcutil.readMRCFile(mrc_path)
    is_mask = isMask(mrc_data)
    out_file_iso = pathutil.checkUniqueFileName(out_dir=out_dir, command="visualise", orig_name=mrcutil.mrc_stem(mrc_path), vis_out="isometric-view", fmt="png")
    createIsometricView(data=mrc_data, out_path=out_file_iso, downsample=params.downsample, voxel_size_nm=voxel_size_nm)
    printVisualiseSummary(mrc_data, is_mask, voxel_size_nm, out_path_mov=None, out_path_iso=out_file_iso)

# =========================
# DEFINE FUNCTION: _load_scene
# =========================
def _load_scene(tomogram, labelled, csv, params, table_name: str, model=None) -> renderutil.Scene:
    '''
    Validate and read the tomogram, labelled MRC and analyse CSV into one scene
    '''
    for path in (tomogram, labelled):
        if path is not None and not mrcutil.validateMRCFile(path):
            raise ValueError(f"{path.name} is not a valid MRC file and will not be processed.")
    lg.debug(f"visualise | Reading MRC files and CSV...")
    tomo_data, tomo_voxel_size_nm = mrcutil.readMRCFile(tomogram)
    # without a labelled file the diameters need centroids in the csv
    seg_data, voxel_size_nm = (None, tomo_voxel_size_nm) if labelled is None else mrcutil.readMRCFile(labelled)
    table = renderutil.read_table(csv, table_name, model)
    return renderutil.make_scene(tomo_data, seg_data, table, voxel_size_nm, params)

# _open_scene: scene for one source from the gui, table_name is its 'tomogram' value in the analyse csv
def _open_scene(tomogram, labelled, csv, table_name, *, params) -> renderutil.Scene:
    return _load_scene(tomogram, labelled, csv, params, table_name)

# ====================
# Define subcommand: overlay
# ====================
def overlay(
        tomogram,
        labelled,
        csv,
        output,
        out_format,
        slice,
        export_mp4,
        diameters=False,
        diameter_text=False,
        model=None,
        **overrides,
):
    '''
    Overlay labelled EV components onto a tomogram and save as an image.

    Reads a tomogram MRC and a labelled component MRC (from [bold]label[/bold]),
    filters displayed labels using an [bold]analyse[/bold] CSV, and renders a
    colour-coded overlay. Outputs a tiled Z-slice panel by default, or a single
    slice with [bold]--slice[/bold]. With [bold]--diameters[/bold] each EV also
    gets a circle at its centroid showing the measured diameter.
    '''
    # Load configuration file
    lg.debug(f"visualise isoview | Loading configuration file...")
    config, evaluator_dir = confutil.load_config(output)
    # If CLI overrides provided:
    lg.debug(f"visualise isoview | Setting run parameters...")
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.visualise.model_copy(update=updates)
    scene = _load_scene(tomogram, labelled, csv, params, labelled.name, model)
    layers = renderutil.Layers(segmentation=True, diameters=diameters, diameter_text=diameter_text)
    lg.info(f"overlay | {int(scene.seg.max())} total components in labelled volume. {len(scene.colours)} EV components will be overlaid using style: '{params.overlay_style}'.")
    # Create output directory and file path
    lg.debug(f"overlay | Creating output directory structure...")
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "visualise")
    confutil.write_params(params, out_dir)
    lg.debug(f"overlay | Defining output file...")
    out_file = pathutil.checkUniqueFileName(out_dir=out_dir, command="overlay", orig_name=mrcutil.mrc_stem(tomogram), overlay_style=params.overlay_style, fmt=out_format)

    # Render static image
    if slice is not None:
        lg.debug(f"overlay | Rendering single-slice image...")
        renderutil.single_slice(scene, slice, layers, out_file, labelled.name, params)
        print(f"Single-slice image (z={slice}) saved to: {out_file}\n")
    else:
        lg.debug(f"overlay | Rendering tiled image...")
        renderutil.tile_slices(scene, layers, params.n_slices, out_file, labelled.name, params)
        print(f"Tiled panel ({params.n_slices} slices) saved to: {out_file}\n")

    # Optionally render movie
    if export_mp4:
        writers = animation.writers.list()
        fmt = "mp4" if "ffmpeg" in writers else "gif"
        lg.debug(f"overlay | Defining output file for overlay movie...")
        out_file_mov = pathutil.checkUniqueFileName(out_dir=out_dir, command="overlay", orig_name=mrcutil.mrc_stem(tomogram), overlay_style=params.overlay_style, fmt=fmt)
        lg.debug(f"overlay | Rendering overlay movie...")
        renderutil.slice_movie(scene, layers, out_file_mov, labelled.name, params)
        print(f"Overlay movie saved to: {out_file_mov}\n")

# ====================
# Define subcommand: figure
# ====================
def figure(
        tomogram,
        labelled,
        csv,
        output,
        out_format,
        slice,
        segmentation,
        diameters,
        diameter_text,
        scale_bar,
        model=None,
        **overrides,
):
    '''
    Export one slice as a static figure (png, svg or pdf)
    '''
    lg.debug(f"visualise figure | Loading configuration file...")
    config, evaluator_dir = confutil.load_config(output)
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.visualise.model_copy(update=updates)
    scene = _load_scene(tomogram, labelled, csv, params, labelled.name, model)
    layers = renderutil.Layers(segmentation=segmentation, diameters=diameters, diameter_text=diameter_text, scale_bar=scale_bar)
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "visualise")
    confutil.write_params(params, out_dir)
    out_file = pathutil.checkUniqueFileName(out_dir=out_dir, command="visualise", orig_name=mrcutil.mrc_stem(tomogram), vis_out=f"figure-z{slice}", fmt=out_format)
    exportutil.export_figure(scene, slice, layers, params, out_file, tomogram=tomogram, labelled=labelled, csv=csv, table_name=labelled.name, model=model)
    print(f"Figure saved to: {out_file}")
    print(f"Sidecar saved to: {out_file.with_name(out_file.name + exportutil.SIDECAR_SUFFIX)}\n")

# ====================
# Define subcommand: gui
# ====================
def gui(labelled_dir, tomogram_dir, csv, output, **overrides):
    '''
    Open the interactive visualise GUI
    '''
    try:
        # import PySide6 first so a missing extra is reported even when the window module is already loaded
        import PySide6  # noqa: F401
        from evaluator.commands.visualise.gui import window
    except ModuleNotFoundError as e:
        if not (e.name or "").startswith("PySide6"):
            raise
        raise RuntimeError("The visualise gui needs PySide6. Install it with: pip install 'evaluator[gui]'") from e
    lg.debug(f"visualise gui | Loading configuration file...")
    config, evaluator_dir = confutil.load_config(output)
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.visualise.model_copy(update=updates)
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "visualise")
    window.run(params, out_dir=out_dir, loader=partial(_open_scene, params=params), labelled_dir=labelled_dir, tomogram_dir=tomogram_dir, csv=csv)

# ====================
# Define subcommand: regenerate
# ====================
def regenerate(sidecar, output):
    '''
    Regenerate a figure from its sidecar JSON
    '''
    out_file = exportutil.regenerate(sidecar, out_dir=output)
    print(f"Figure regenerated at: {out_file}\n")

# =========================
# DEFINE FUNCTION: isMask
# =========================
def isMask(data: numpy.ndarray) -> bool:
    '''
    Heuristically determine whether an MRC volume is a binary segmentation mask.
    A volume is treated as a mask if it contains only two unique values.
    '''
    return len(numpy.unique(data)) <= 2

# =========================
# DEFINE FUNCTION: saveGif
# =========================
def saveGif(anim, out_path: Path, fps: float):
    '''
    Save a matplotlib animation as a GIF using Pillow.
    '''
    try:
        writer = animation.PillowWriter(fps=fps)
        anim.save(str(out_path), writer=writer, dpi=100)
    except Exception as e:
        raise RuntimeError(f"Error writing '{out_path.name}' using Pillow: {e}.")

# =========================
# DEFINE FUNCTION: createMovie
# =========================
def createMovie(data: numpy.ndarray, out_path: Path, fps: float, is_mask: bool, voxel_size_nm):
    '''
    Generate a Z-stack movie where each frame is one XY slice.
    Saved as MP4 if FFMpeg is available, otherwise falls back to GIF.
    '''
    n_z = data.shape[0]
    scale_label = "nm" if voxel_size_nm is not None else "vox"
    if is_mask:
        display = data.astype(numpy.float32)
        cmap = "binary_r"
        vmin, vmax = 0.0, 1.0
    else:
        display = displayutil.normaliseArray(data)
        cmap = "gray"
        vmin, vmax = 0.0, 1.0
    fig, ax = plt.subplots(figsize=(6, 6))
    fig.patch.set_facecolor("black")
    ax.set_facecolor("black")
    ax.axis("off")
    im = ax.imshow(display[0], cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest", origin="upper")
    z_label_val = (0 * voxel_size_nm) if voxel_size_nm is not None else 0
    title = ax.set_title(f"Z = {z_label_val:.1f} {scale_label}  (slice 1 / {n_z})", color="white", fontsize=9, pad=4)
    def update(frame_idx):
        im.set_data(display[frame_idx])
        z_val = (frame_idx * voxel_size_nm) if voxel_size_nm is not None else frame_idx
        title.set_text(f"Z = {z_val:.1f} {scale_label}  (slice {frame_idx + 1} / {n_z})")
        return im, title
    anim = animation.FuncAnimation(fig, update, frames=n_z, interval=1000.0 / fps, blit=True)
    if out_path.suffix == ".mp4":
        try:
            writer = animation.FFMpegWriter(fps=fps, metadata={"title": out_path.stem}, bitrate=1800)
            anim.save(str(out_path), writer=writer, dpi=150)
        except Exception as e:
            raise RuntimeError(f"Error writing '{out_path.name}' using FFMpeg: {e}.")
    else:
        saveGif(anim, out_path, fps)
    plt.close(fig)

# =========================
# DEFINE FUNCTION: createIsometricView
# =========================
def createIsometricView(data: numpy.ndarray, out_path: Path, downsample: int, voxel_size_nm):
    '''
    Render an isometric 3D surface view of a binary segmentation mask using marching cubes.
    '''
    vol = data.astype(numpy.uint8)
    if downsample > 1:
        vol = vol[::downsample, ::downsample, ::downsample]
    if vol.sum() == 0:
        lg.warning("visualise | Segmentation mask is entirely zero after downsampling — skipping isometric render.")
        return
    spacing = (voxel_size_nm * downsample,) * 3 if voxel_size_nm is not None else (float(downsample),) * 3
    axis_unit = "nm" if voxel_size_nm is not None else "vox"
    try:
        verts, faces, _, _ = measure.marching_cubes(vol, level=0.5, spacing=spacing)
    except (ValueError, RuntimeError) as e:
        raise RuntimeError(f"visualise | Marching cubes failed during isometric view generation: {e}")
    mesh = Poly3DCollection(verts[faces], alpha=0.75, linewidths=0)
    mesh.set_facecolor([0.3, 0.7, 1.0])
    mesh.set_edgecolor("none")
    fig = plt.figure(figsize=(7, 7))
    fig.patch.set_facecolor("black")
    ax = fig.add_subplot(111, projection="3d")
    ax.set_facecolor("black")
    ax.add_collection3d(mesh)
    for dim, (getter, setter) in enumerate(zip([verts[:, 0], verts[:, 1], verts[:, 2]], [ax.set_xlim, ax.set_ylim, ax.set_zlim])):
        pad = (getter.max() - getter.min()) * 0.05
        setter(getter.min() - pad, getter.max() + pad)
    ax.set_xlabel(f"X ({axis_unit})", color="white", labelpad=6)
    ax.set_ylabel(f"Y ({axis_unit})", color="white", labelpad=6)
    ax.set_zlabel(f"Z ({axis_unit})", color="white", labelpad=6)
    ax.tick_params(colors="white")
    for pane in [ax.xaxis.pane, ax.yaxis.pane, ax.zaxis.pane]:
        pane.fill = False
        pane.set_edgecolor("none")
    ax.view_init(elev=35.264, azim=45)
    ax.set_title("Isometric mask render", color="white", pad=10)
    fig.savefig(str(out_path), dpi=200, bbox_inches="tight", facecolor="black")
    plt.close(fig)

# =========================
# DEFINE FUNCTION: printVisualiseSummary
# =========================
def printVisualiseSummary(data: numpy.ndarray, is_mask: bool, voxel_size_nm, out_path_mov, out_path_iso):
    print(f"\n[bold]EValuator visualise summary[/bold]")
    print(f"- Volume shape (Z, Y, X): {data.shape}")
    print(f"- Volume type: {'segmentation mask' if is_mask else 'greyscale tomogram'}")
    if voxel_size_nm:
        print(f"- Voxel size: {voxel_size_nm:.4f} nm")
    else:
        print(f"- Voxel size not found in MRC header. Units will be in voxels.")
    if out_path_mov:
        print(f"- Z-stack movie saved as: {out_path_mov.name}")
    if out_path_iso:
        print(f"- Isometric view saved as: {out_path_iso.name}")
    if not out_path_mov and not out_path_iso:
        print(f"No results to save.\n")
    else:
        if out_path_mov:
            print(f"Result(s) saved to: {out_path_mov.parent}\n")
        elif out_path_iso:
            print(f"Result(s) saved to: {out_path_iso.parent}\n")