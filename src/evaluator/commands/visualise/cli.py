'''
=======================================
EValuator: TOMOGRAM VISUALISER
=======================================
'''
# ====================
# Import external dependencies
# ====================
import matplotlib, typer
from pathlib import Path
from typing import Annotated, Literal, Optional
matplotlib.use("Agg")

# ====================
# Import EValuator utilities
# ====================
from evaluator.commands.visualise import visualise as visualiseFuncs

# ====================
# Initialise typer as evaluatorVisualise
# ====================
evaluatorVisualise = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
)

# ====================
# Define subcommand: isoview
# ====================
@evaluatorVisualise.command(name="isoview", rich_help_panel="Visualise Commands")
def visualise(
    # Define input argument: single MRC file or directory of MRC files
    input: Annotated[
        Path,
        typer.Argument(
            help="Path to either a single MRC file or a directory containing multiple MRC files.",
            exists=True,
            file_okay=True,
            dir_okay=True,
            readable=True,
        )
    ],
    # Define output option: output directory, defaults to current working directory
    output: Annotated[
        Path | None,
        typer.Option(
            "-o", "--out-dir",
            help="Path to output directory. Output files will be written under '.../evaluator/visualise/'.",
            file_okay=False,
            dir_okay=True,
            writable=True,
        )
    ] = Path("."),
    # Define downsample option: downsampling factor for isometric render
    downsample: Annotated[
        Optional[int],
        typer.Option("--downsample", help="Downsampling factor for isometric render.", min=1)
    ] = None,
    jobs: Annotated[
        Optional[int],
        typer.Option('-j', '--jobs', help='Maximum parallel worker processes (default: CPU count)', min=1, rich_help_panel='Batch Options')
    ] = None,
):
    '''
    Generate an isometric surface render from an MRC file
    '''
    visualiseFuncs.generate_isometric_view(input, output, downsample=downsample, max_workers=jobs)

# ====================
# Define subcommand: movie
# ====================
@evaluatorVisualise.command(rich_help_panel="Visualise Commands")
def movie(
# Define input argument: single MRC file or directory of MRC files
    input: Annotated[
        Path,
        typer.Argument(
            help="Path to either a single MRC file or a directory containing multiple MRC files.",
            exists=True,
            file_okay=True,
            dir_okay=True,
            readable=True,
        )
    ],
    # Define output option: output directory, defaults to current working directory
    output: Annotated[
        Path | None,
        typer.Option(
            "-o", "--out-dir",
            help="Path to output directory. Output files will be written under '.../evaluator/visualise/'.",
            file_okay=False,
            dir_okay=True,
            writable=True,
        )
    ] = Path("."),
    # Define fps option: frame rate for Z-stack movie
    fps: Annotated[
        Optional[int],
        typer.Option("--fps", help="Frame rate for Z-stack movie.", min=0)
    ] = None,
    jobs: Annotated[
        Optional[int],
        typer.Option('-j', '--jobs', help='Maximum parallel worker processes (default: CPU count)', min=1, rich_help_panel='Batch Options')
    ] = None,
):
    '''
    Generate a Z-stack movie from an MRC file
    '''
    visualiseFuncs.generate_movie(input, output, fps=fps, max_workers=jobs)



@evaluatorVisualise.command(name="overlay", rich_help_panel="Visualise Commands")
def overlay(
    # Define tomogram argument: unsegmented tomogram MRC
    tomogram: Annotated[
        Path,
        typer.Argument(
            help="Path to unsegmented tomogram MRC.",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
        )
    ],
    # Define labelled argument: labelled component MRC (output of `label`)
    labelled: Annotated[
        Path,
        typer.Argument(
            help="Path to labelled component MRC (output of [bold]label[/bold]).",
            exists=True,
            file_okay=True,
            dir_okay=False,
            readable=True,
        )
    ],
    # Define csv option: EValuator analyse CSV to filter displayed labels
    csv: Annotated[
        Path,
        typer.Option(
            "-c", "--csv",
            help="Path to EValuator analyse results: a results file or the analyse output directory. Only labels present in the results will be overlaid.",
            exists=True,
            file_okay=True,
            dir_okay=True,
            readable=True,
        )
    ],
    model: Annotated[
        Optional[Path],
        typer.Option("--model", help="Path to EValuator model results: a results file or the model output directory. Adds model_diameter_nm (twice the fitted radius, empty for unreliable fits) to the table; draw it with --diameter-column model_diameter_nm.", exists=True, file_okay=True, dir_okay=True, readable=True)
    ] = None,
    # Define output option: output directory, defaults to current working directory
    output: Annotated[
        Path | None,
        typer.Option(
            "-o", "--out-dir",
            help="Path to output directory. Output files will be written under '.../evaluator/visualise/'.",
            file_okay=False,
            dir_okay=True,
            writable=True,
        )
    ] = Path("."),
    # Define out_format option: image file format
    out_format: Annotated[
        Literal["png", "jpg", "tiff"],
        typer.Option("-f", "--out-format", help="File format for output image.")
    ] = "png",
    # Define slice option: render a single Z-slice instead of a tiled panel
    slice: Annotated[
        Optional[int],
        typer.Option("--slice", help="Render a single Z-slice at this index instead of a tiled panel.", min=0)
    ] = None,
    # Define export_mp4 option: export a Z-stack overlay movie
    export_mp4: Annotated[
        bool,
        typer.Option("--export-mp4", help="Export a Z-stack MP4 (or GIF fallback) overlay movie alongside the static image.")
    ] = False,
    # Define diameters option: draw the measured diameters as circles
    diameters: Annotated[
        bool,
        typer.Option("--diameters", help="Draw each EV's measured diameter as a circle at its centroid, labelled with its component ID (shrinks with distance from centroid in z).")
    ] = False,
    # Define diameter_text option: add the value to each circle label
    diameter_text: Annotated[
        bool,
        typer.Option("--diameter-text", help="Add the diameter value to each circle label. Only used with --diameters.")
    ] = False,
    # CLI overrides
    # Define style option: overlay rendering style
    overlay_style: Annotated[
        Optional[Literal["both", "filled", "outlined"]],
        typer.Option("-s", "--style", help="Overlay style for labelled output image.")
    ] = None,
    # Define n_slices option: number of tiles in the panel
    n_slices: Annotated[
        Optional[int],
        typer.Option("--n-slices", help="Number of evenly-spaced slices in the tiled panel.", min=0)
    ] = None,
    # Define diameter_column option: analyse CSV column used for the circle size
    diameter_column: Annotated[
        Optional[str],
        typer.Option("--diameter-column", help="Table column drawn as the diameter (an analyse column, or model_diameter_nm with --model).")
    ] = None,
):
    '''
    Overlay labelled EV components onto a tomogram and save as an image
    '''
    visualiseFuncs.overlay(tomogram, labelled, csv, output, out_format, slice, export_mp4, diameters, diameter_text, model=model, overlay_style=overlay_style, n_slices=n_slices, diameter_column=diameter_column)

# ====================
# Define subcommand: figure
# ====================
@evaluatorVisualise.command(name="figure", rich_help_panel="Visualise Commands")
def figure(
    tomogram: Annotated[
        Path,
        typer.Argument(help="Path to unsegmented tomogram MRC.", exists=True, file_okay=True, dir_okay=False, readable=True)
    ],
    labelled: Annotated[
        Path,
        typer.Argument(help="Path to labelled component MRC (output of [bold]label[/bold]).", exists=True, file_okay=True, dir_okay=False, readable=True)
    ],
    csv: Annotated[
        Path,
        typer.Option("-c", "--csv", help="Path to EValuator analyse results: a results file or the analyse output directory.", exists=True, file_okay=True, dir_okay=True, readable=True)
    ],
    slice: Annotated[
        int,
        typer.Option("--slice", help="Z-slice to export.", min=0)
    ],
    output: Annotated[
        Path | None,
        typer.Option("-o", "--out-dir", help="Path to output directory. Output files will be written under '.../evaluator/visualise/'.", file_okay=False, dir_okay=True, writable=True)
    ] = Path("."),
    out_format: Annotated[
        Literal["png", "svg", "pdf"],
        typer.Option("-f", "--out-format", help="File format. svg and pdf keep the overlays as vector graphics.")
    ] = "pdf",
    segmentation: Annotated[
        bool,
        typer.Option("--segmentation", help="Draw the labelled segmentation.")
    ] = False,
    diameters: Annotated[
        bool,
        typer.Option("--diameters", help="Draw each EV's measured diameter as a circle at its centroid.")
    ] = False,
    diameter_text: Annotated[
        bool,
        typer.Option("--diameter-text", help="Add the diameter value to each circle label. Only used with --diameters.")
    ] = False,
    scale_bar: Annotated[
        bool,
        typer.Option("--scale-bar/--no-scale-bar", help="Draw a scale bar in nm.")
    ] = True,
    export_scale: Annotated[
        Optional[float],
        typer.Option("--export-scale", help="Export resolution as a multiple of the on-screen figure.", min=0.1)
    ] = None,
    overlay_style: Annotated[
        Optional[Literal["both", "filled", "outlined"]],
        typer.Option("-s", "--style", help="Segmentation overlay style.")
    ] = None,
    model: Annotated[
        Optional[Path],
        typer.Option("--model", help="Path to EValuator model results: a results file or the model output directory. Adds model_diameter_nm (twice the fitted radius, empty for unreliable fits) to the table; draw it with --diameter-column model_diameter_nm.", exists=True, file_okay=True, dir_okay=True, readable=True)
    ] = None,
    diameter_column: Annotated[
        Optional[str],
        typer.Option("--diameter-column", help="Table column drawn as the diameter (an analyse column, or model_diameter_nm with --model).")
    ] = None,
):
    '''
    Export one slice as a static figure (png, svg or pdf)
    '''
    visualiseFuncs.figure(tomogram, labelled, csv, output, out_format, slice, segmentation, diameters, diameter_text, scale_bar, model=model, export_scale=export_scale, overlay_style=overlay_style, diameter_column=diameter_column)

# ====================
# Define subcommand: regenerate
# ====================
@evaluatorVisualise.command(name="regenerate", rich_help_panel="Visualise Commands")
def regenerate(
    sidecar: Annotated[
        Path,
        typer.Argument(help="Path to a figure sidecar JSON written by [bold]figure[/bold] or the GUI.", exists=True, file_okay=True, dir_okay=False, readable=True)
    ],
    output: Annotated[
        Path | None,
        typer.Option("-o", "--out-dir", help="Path to output directory. Default: next to the sidecar, replacing the figure.", file_okay=False, dir_okay=True, writable=True)
    ] = None,
):
    '''
    Regenerate a figure from its sidecar JSON
    '''
    visualiseFuncs.regenerate(sidecar, output)


# ====================
# Define subcommand: gui
# ====================
@evaluatorVisualise.command(name="gui", rich_help_panel="Visualise Commands")
def gui(
    labelled_dir: Annotated[
        Optional[Path],
        typer.Option("--labelled-dir", help="Directory holding labelled tomograms (output of [bold]label[/bold]). Optional: can be chosen in the window.", exists=True, file_okay=False, dir_okay=True, readable=True)
    ] = None,
    tomogram_dir: Annotated[
        Optional[Path],
        typer.Option("--tomogram-dir", help="Directory holding unlabelled tomograms. Optional: can be chosen in the window.", exists=True, file_okay=False, dir_okay=True, readable=True)
    ] = None,
    csv: Annotated[
        Optional[Path],
        typer.Option("-c", "--csv", help="Path to EValuator analyse results: a results file or the analyse output directory. Optional: can be chosen in the window.", exists=True, file_okay=True, dir_okay=True, readable=True)
    ] = None,
    output: Annotated[
        Path,
        typer.Option("-o", "--out-dir", help="Path to output directory. Exported figures will be written under '.../evaluator/visualise/'.", file_okay=False, dir_okay=True, writable=True)
    ] = Path("."),
    export_scale: Annotated[
        Optional[float],
        typer.Option("--export-scale", help="Export resolution as a multiple of the on-screen figure.", min=0.1)
    ] = None,
    overlay_style: Annotated[
        Optional[Literal["both", "filled", "outlined"]],
        typer.Option("-s", "--style", help="Segmentation overlay style.")
    ] = None,
    diameter_column: Annotated[
        Optional[str],
        typer.Option("--diameter-column", help="Table column drawn as the diameter (an analyse column, or model_diameter_nm with --model).")
    ] = None,
):
    '''
    Open an interactive visualise GUI: raw tomogram, segmentation and diameter layers, with figure export. Needs the [bold]gui[/bold] extra.
    '''
    visualiseFuncs.gui(labelled_dir, tomogram_dir, csv, output, export_scale=export_scale, overlay_style=overlay_style, diameter_column=diameter_column)
