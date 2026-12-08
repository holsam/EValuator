# EValuator - visualise

## Overview
The `visualise` command generates visual outputs from MRC data. It has six subcommands, each serving a distinct purpose:

| Subcommand | Input | Output |
|---|---|---|
| [`movie`](#movie) | Any MRC file (tomogram or segmentation mask) | Z-stack movie (`.mp4` or `.gif`) |
| [`isoview`](#isoview) | Binary segmentation mask MRC | Isometric 3D surface render (`.png`) |
| [`overlay`](#overlay) | Tomogram MRC + labelled MRC + analyse CSV | Colour-coded EV overlay image, optionally with measured diameters |
| [`figure`](#figure) | Tomogram MRC + labelled MRC + analyse CSV | One slice as a static figure (`.png`, `.svg` or `.pdf`) with a sidecar JSON |
| [`regenerate`](#regenerate) | Figure sidecar JSON | The figure drawn again |
| [`gui`](#gui) | Tomogram MRC + labelled MRC + analyse CSV | Interactive diameter check with figure export |

`movie` and `isoview` are standalone tools for quick data inspection and can be used independently at any point. `overlay`, `figure` and `gui` are the final step of the EValuator workflow, intended for visual validation of the `analyse` pipeline results.


## `movie`

### Overview

Generates a Z-stack movie where each frame is one XY slice of the input MRC volume, with Z advancing over time. Works with both greyscale tomograms and binary segmentation masks.

The movie is saved as `.mp4` if [FFmpeg](https://ffmpeg.org) is available on the system (`ffmpeg` must be on the `PATH`). If FFmpeg is not available, EValuator falls back to saving a `.gif` using [Pillow](https://pillow.readthedocs.io).

### Usage

```
Usage: evaluator visualise movie [OPTIONS] INPUT

Arguments:
  INPUT       Path to an MRC file.  [required]

Options:
  -o, --out-dir PATH  Path to output directory. Results will be written under
                      '.../evaluator/visualise/'.  [default: .]
  --fps INTEGER       Frame rate for the Z-stack movie.  [default: 45; ≥0]
  -h, --help          Show this message and exit.
```

### Input

`movie` accepts a single MRC file. The file type is detected automatically:

- **Greyscale tomogram**: contrast is normalised to [0, 1] by clipping to the 1st-99th percentile before display, to avoid contrast collapse from outlier voxels.
- **Segmentation mask**: displayed as a binary (`binary_r`) colourmap.

### Options

#### `--fps`

Frame rate (frames per second) for the Z-stack movie. The default of 45 fps gives a smooth preview for typical cryo-ET tomograms with a few hundred Z-slices.

### Output

```sh
# Output naming convention
{input filename stem}_Zstack-movie.{mp4|gif}

# Example
Z-stack movie saved to: .../evaluator/visualise/tomo_1_Zstack-movie.mp4
```

If a file with this name already exists, a numeric suffix is appended. Each frame's title shows the current Z position in nm (if voxel size is available from the MRC header) or in voxels otherwise.

---

## `isoview`

### Overview

Generates a static isometric 3D surface render of a binary segmentation mask using the marching cubes algorithm. Only available for binary segmentation masks; the command will not produce meaningful output for greyscale tomograms.

The membrane surface mesh is rendered as a `Poly3DCollection` in `matplotlib` using a light-blue colour, viewed from the standard isometric camera angle (45° azimuth, ~35.3° elevation). Axis labels show physical dimensions in nm if voxel size is available, otherwise in voxels.

### Usage

```
Usage: evaluator visualise isoview [OPTIONS] INPUT

Arguments:
  INPUT            Path to a binary segmentation mask MRC file.  [required]

Options:
  -o, --out-dir PATH    Path to output directory. Results will be written under
                        '.../evaluator/visualise/'.  [default: .]
  --downsample INTEGER  Downsampling factor applied before isometric surface
                        rendering.  [default: 2; ≥1]
  -h, --help            Show this message and exit.
```

### Options

#### `--downsample`

Integer downsampling factor applied to the volume before computing the isometric surface render. Marching cubes is computationally expensive on large volumes; downsampling reduces this at the cost of surface smoothness. The default factor of 2 subsamples every other voxel in each dimension. Set to `1` to disable downsampling (not recommended for large volumes).

### Output

```sh
# Output naming convention
{input filename stem}_isometric-view.png

# Example
Isometric render saved to: .../evaluator/visualise/tomo_seg_isometric-view.png
```

If a file with this name already exists, a numeric suffix is appended.

---

## `overlay`

### Overview

Overlays colour-coded EV segmentations onto slices of the corresponding cryo-ET tomogram and saves the result as an image. It is intended as a quick visual check that the `analyse` pipeline has correctly identified and measured the EVs in a given tomogram.

`overlay` requires the labelled MRC produced by [`evaluator label`](label.md) and the CSV produced by [`evaluator analyse`](analyse.md). Only components whose `label` value appears in the CSV (matched by filename) are rendered — components that were filtered out during `analyse` are not shown.

By default, `overlay` renders a tiled panel of evenly-spaced Z-slices spanning the full depth of the tomogram. A single Z-slice can be requested using `--slice`. The overlay style (filled regions, contour outlines, or both) can also be controlled.

### Usage

```
Usage: evaluator visualise overlay [OPTIONS] TOMOGRAM LABELLED

Arguments:
  TOMOGRAM  Path to the unsegmented tomogram as an MRC file.  [required]
  LABELLED  Path to the corresponding labelled component MRC (output of
            label).  [required]

Options:
  -c, --csv PATH              Path to the corresponding EValuator analyse
                              output CSV. Only EV components listed in this
                              CSV will be overlaid.  [required]
  -o, --out-dir PATH          Path to output directory. Results will be written
                              under '.../evaluator/visualise/'.
                              [default: .]
  -f, --out-format [png|jpg|tiff]
                              File format to save the output image as.
                              [default: png]
  -s, --style [both|filled|outlined]
                              Overlay style.  [default: both]
  --slice INTEGER             Render a single Z-slice at this index instead of
                              a tiled panel.  [≥0]
  --n-slices INTEGER          Number of evenly-spaced slices in the tiled panel.
                              [default: 9; ≥0]
  --export-mp4                Export a Z-stack MP4 (or GIF fallback) of the
                              overlay alongside the static image.
  --diameters                 Draw each EV's measured diameter as a circle at
                              its centroid, labelled with its component ID.
  --diameter-text             Add the diameter value to each circle label.
                              Only used with --diameters.
  --diameter-column TEXT      Table column drawn as the diameter (an analyse
                              column, or model_diameter_nm with --model).
                              [default: diameter_column in [visualise]]
  --model PATH                Model results: a results file or the model output
                              directory. Adds model_diameter_nm (see --model).
  -h, --help                  Show this message and exit.
```

### Input

`overlay` requires three inputs:

- **`TOMOGRAM`**: the original greyscale cryo-ET tomogram (`.mrc`), used as the background image in all panels.
- **`LABELLED`**: the labelled component MRC produced by `evaluator label`. This must have the same shape as the tomogram.
- **`--csv`**: analyse results, either a single results file (for example the combined `analyse_results_all.csv`) or the `evaluator/analyse/` directory of per-tomogram files. The results determine which connected components are rendered as EVs. Only components whose `tomogram` field matches the labelled MRC filename and whose `label` value is present in the results are overlaid.
- **`--model`** (optional): model results, either a results file or the `evaluator/model/` directory. The fitted diameter for each component is added to the table as `model_diameter_nm` (twice the fitted radius; empty where the fit is not reliable). Draw it with `--diameter-column model_diameter_nm`; components without a value get no circle. Analyse and model rows are matched on the tomogram stem and the component label.

The tomogram and labelled MRC files must have identical dimensions. If they do not, `overlay` will exit with an error.

### Options

#### `--style`

Controls the appearance of the overlay:

| Style | Description |
|---|---|
| `both` | Semi-transparent filled regions and contour outlines, with component label numbers at centroids. This is the default. |
| `filled` | Semi-transparent filled regions only, with label numbers at centroids. |
| `outlined` | Contour outlines only (using `skimage.measure.find_contours`), with label numbers at contours. |

Each EV component is assigned a unique colour from the `tab20` matplotlib colourmap. Colours cycle if there are more than 20 components.

#### `--n-slices`

Controls how many Z-slices appear in the tiled panel. Slices are selected by `numpy.linspace` across the full Z range of the tomogram, giving an evenly-spaced overview of the full depth. Slices are arranged in a roughly square grid. The default of 9 slices fits a 3×3 grid. This option has no effect if `--slice` is used.

#### `--slice`

Renders a single Z-slice at the given index instead of the tiled panel. The index must be within the valid Z range of the tomogram (`0` to `n_z - 1`). If the index is out of range, `overlay` exits with an error.

#### `--diameters`

Draws, for each EV, the cross-section of a sphere of the measured diameter, centred on the component centroid. The centroid is read from the `centroid_z_vox`, `centroid_y_vox` and `centroid_x_vox` columns of the analyse table. An older analyse table without these columns falls back to the mean position of each component's voxels in the labelled MRC.

On each slice the circle radius is `sqrt(R² - dz²)`, where `R` is the sphere radius and `dz` is the distance of the slice from the centroid along z. Nothing is drawn once the slice is outside the sphere, so no full-size circle floats over slices where the vesicle is not visible.

Each circle carries a `+` at the centroid and the component ID (the `label` column), so a suspicious circle can be traced to its row. Components whose `is_vesicle_like` value is `False` are drawn dashed. A fragmented or open vesicle has a centroid that drifts from its true centre, so a circle that does not sit on its vesicle marks a dubious component. With `--diameters`, component numbers from the segmentation layer are dropped so each ID appears once.

#### `--diameter-text`

Adds the diameter and its unit to each circle label, for example `3: 80 nm`.

#### `--diameter-column`

The table column used for the circle size. Its default is `diameter_column` in the `[visualise]` config section, `equiv_diameter_nm`. The analyse table also holds `xy_diameter_nm`, which can be drawn for comparison. Values are converted with the voxel size when the table's `measurement_units` is `nm`; a table in voxels is drawn as it is.

#### `--export-mp4`

When supplied, renders an additional Z-stack movie of the overlay (saved as `.mp4` if FFMpeg is available, otherwise `.gif`). The movie scrolls through all XY slices with the EV overlay applied.

#### `--model`

Draws fitted diameters from model results instead of analyse diameters. Example:

```sh
evaluator visualise overlay tomo.mrc evaluator/label/tomo_labelled.mrc.gz \
    -c evaluator/analyse --model evaluator/model \
    --diameters --diameter-column model_diameter_nm
```

### Output

Image files are written in the output directory (default: current working directory) under `evaluator/visualise/`, following the naming convention below:

```sh
# Output naming convention
{tomogram filename stem}_overlay-{overlay style}.{image format}

# Example: overlaying tomo_denoised_1.mrc with options: -f png -s both
Image saved to: evaluator/visualise/tomo_denoised_1_overlay-both.png
```

If a file with this name already exists, a numeric suffix is appended (`tomo_denoised_1_overlay-both-1.png`, and so on).

### Tiled panel output

The tiled panel shows each selected Z-slice as a greyscale background with the EV overlay applied. Each tile is annotated with its Z-index in the top-left corner. A shared legend listing each EV label and its assigned colour is placed below the panel.

### Single-slice output

The single-slice image shows the full XY extent of the tomogram at the selected Z-index, with the overlay and a legend placed in the lower-right corner.

### Image settings

Default image settings are as follows:

- Image resolution: 300 dpi
- Overlay fill opacity: 0.35
- Outline (contour) line width: 1.0
- Label font size: 6

Z labels, component labels and circle line widths all use the same `label_fontsize` and `contour_linewidth` values, in every output.

---

## `figure`

### Overview

Exports one Z-slice as a static figure. The figure is drawn offscreen at `export_scale` times the tomogram's width in pixels (default 3), with no title or legend. The figure is a fixed 6 inches wide, so font sizes and line widths in points match across tomograms of any size.

`svg` and `pdf` keep circles, contours and text as vector graphics. The tomogram slice and the filled segmentation layer are raster images. Text in `svg` stays editable text, and `pdf` embeds TrueType fonts.

### Usage

```
Usage: evaluator visualise figure [OPTIONS] TOMOGRAM LABELLED

Arguments:
  TOMOGRAM  Path to unsegmented tomogram MRC.  [required]
  LABELLED  Path to labelled component MRC (output of label).  [required]

Options:
  -c, --csv PATH              Path to EValuator analyse results: a results file
                              or the analyse output directory.  [required]
  --slice INTEGER             Z-slice to export.  [required; ≥0]
  -o, --out-dir PATH          Path to output directory. Results will be written
                              under '.../evaluator/visualise/'.  [default: .]
  -f, --out-format [png|svg|pdf]
                              File format. svg and pdf keep the overlays as
                              vector graphics.  [default: pdf]
  --segmentation              Draw the labelled segmentation.
  --diameters                 Draw each EV's measured diameter as a circle at
                              its centroid.
  --diameter-text             Add the diameter value to each circle label.
                              Only used with --diameters.
  --scale-bar / --no-scale-bar
                              Draw a scale bar in nm.  [default: scale-bar]
  --export-scale FLOAT        Export resolution as a multiple of the on-screen
                              figure.  [default: 3.0]
  -s, --style [both|filled|outlined]
                              Segmentation overlay style.
  --model PATH                Model results: a results file or the model output
                              directory. Adds model_diameter_nm (see --model).
  --diameter-column TEXT      Table column drawn as the diameter (an analyse
                              column, or model_diameter_nm with --model).
  -h, --help                  Show this message and exit.
```

With no layer options, `figure` exports the raw tomogram slice alone. `--segmentation` adds the segmentation and `--diameters` adds the diameter circles. The diameter options behave as they do for [`overlay`](#diameters).

### Scale bar

The scale bar is computed from the voxel size in the MRC header. Its length is the longest 1, 2 or 5 times a power of ten (for example 50 nm or 100 nm) that fits within a fifth of the image width. It is drawn at the bottom left. If the header has no voxel size, the bar is skipped with a warning.

### Output

```sh
# Output naming convention
{tomogram filename stem}_figure-z{slice}.{png|svg|pdf}
{tomogram filename stem}_figure-z{slice}.{png|svg|pdf}.json

# Example
Figure saved to: .../evaluator/visualise/tomo_denoised_1_figure-z150.pdf
Sidecar saved to: .../evaluator/visualise/tomo_denoised_1_figure-z150.pdf.json
```

If a file with this name already exists, a numeric suffix is appended.

The sidecar JSON records the absolute paths of the tomogram, labelled MRC, CSV and (if given) model results, the slice, the active layers, every `[visualise]` setting in force and the EValuator version. Use [`regenerate`](#regenerate) to draw the figure again. Keep the input files in place, or edit the paths in the sidecar if they move.

---

## `regenerate`

### Overview

Draws a figure again from its sidecar JSON, using the settings recorded in the sidecar rather than the current `config.toml`.

### Usage

```
Usage: evaluator visualise regenerate [OPTIONS] SIDECAR

Arguments:
  SIDECAR  Path to a figure sidecar JSON written by figure or the GUI.  [required]

Options:
  -o, --out-dir PATH  Directory to write the figure to. Default: next to the
                      sidecar, replacing the figure.
  -h, --help          Show this message and exit.
```

---

## `gui`

### Overview

Opens an interactive window for checking each measured diameter by eye against the vesicle it came from. It needs the `gui` extra, for example `uv tool install '.[gui]'`.

### Usage

```
Usage: evaluator visualise gui [OPTIONS]

Options:
  --labelled-dir DIRECTORY    Directory holding labelled tomograms (output of
                              label). Optional: can be chosen in the window.
  --tomogram-dir DIRECTORY    Directory holding unlabelled tomograms. Optional:
                              can be chosen in the window.
  -c, --csv PATH              Analyse results: a results file or the analyse
                              output directory. Optional: can be chosen in the
                              window.
  -o, --out-dir DIRECTORY     Exported figures are written under
                              '.../evaluator/visualise/'.  [default: .]
  --export-scale FLOAT        Export resolution as a multiple of the on-screen
                              figure.  [default: 3.0]
  -s, --style [both|filled|outlined]
                              Segmentation overlay style.
  --diameter-column TEXT      Table column drawn as the diameter (an analyse
                              column, or model_diameter_nm with --model).
  -h, --help                  Show this message and exit.
```

### Controls

| Control | Action |
|---|---|
| Layer presets, keys `1` to `4` | Raw tomogram; + segmentation; + segmentation + diameters; Raw + diameters |
| Diameter values | Add the diameter to each circle label |
| Scale bar | Show the nm scale bar |
| Mouse wheel, `Up`/`Right`, `Down`/`Left` | Next or previous slice |
| `Ctrl` or `Cmd` + wheel | Zoom |
| Right-drag | Pan |
| `F` | Fit the whole slice in view |
| `E` | Export the slice as shown, in the chosen format, with its sidecar |

Exports are written under `evaluator/visualise/` with the naming convention of [`figure`](#figure).

<br>

---
<p align="right"><a href="#evaluator---visualise">^ Back to top</a></p>
