'''
=======================================
EValuator: DISPLAY & OVERLAY UTILITIES
=======================================
Functions for array normalisation, colour assignment, and drawing
labelled EV segmentation overlays onto tomogram slices.
Used by the slice renderer in render.py.
'''

# ====================
# Import external dependencies
# ====================
import matplotlib, numpy, pandas
import matplotlib.pyplot as plt
import matplotlib.patches as mpatch
from pathlib import Path
from skimage import measure
from typing import Optional
matplotlib.use("Agg")

# ====================
# Import internal dependencies
# ====================
from evaluator.utils.settings import lg

# =========================
# DEFINE FUNCTION: normaliseArray
# =========================
def normaliseArray(data: numpy.ndarray) -> numpy.ndarray:
    '''
    Linearly normalises a 2D array to [0.0, 1.0] for greyscale display.
    Clips to the 1st/99th percentile to avoid outlier-driven contrast collapse.
    Returns a zero array if the slice is constant to avoid division by zero.
    '''
    data = data.astype(float)
    lo = numpy.percentile(data, 1)
    hi = numpy.percentile(data, 99)
    if hi == lo:
        return numpy.zeros_like(data)
    return numpy.clip((data - lo) / (hi - lo), 0.0, 1.0)

# =========================
# DEFINE FUNCTION: getValidLabelsFromCSV
# =========================
def getValidLabelsFromCSV(csv_path: Path, seg_filename: str) -> Optional[set]:
    '''
    Reads the EValuator analyse output CSV and returns the set of integer
    component labels that passed the pipeline for the given segmentation filename.
    Returns None if the CSV cannot be read or contains no matching rows.
    '''
    try:
        results = pandas.read_csv(csv_path)
    except Exception as e:
        lg.warning("Could not read CSV <cyan>{}</cyan>:\n{}", csv_path, e)
        return None
    if "tomogram" not in results.columns or "label" not in results.columns:
        lg.warning("CSV <cyan>{}</cyan> is not in compatible format.", csv_path)
        return None
    matches = results[results["tomogram"] == seg_filename]
    if matches.empty:
        lg.warning("No entries for {} found in CSV {}.", seg_filename, csv_path)
        return None
    return set(matches["label"].astype(int).tolist())

# =========================
# DEFINE FUNCTION: assignLabelColours
# =========================
def assignLabelColours(valid_labels: set, params) -> dict:
    '''
    Assigns a unique RGBA colour to each valid label using the configured colourmap.
    Colours cycle if there are more labels than colours in the map.
    '''
    cmap = plt.get_cmap(params.colourmap)
    n_colours = cmap.N if hasattr(cmap, "N") else 256
    sorted_labels = sorted(valid_labels)
    return {label: cmap(i % n_colours) for i, label in enumerate(sorted_labels)}

# =========================
# DEFINE FUNCTION: getLabelCentroid2D
# =========================
def getLabelCentroid2D(seg_slice: numpy.ndarray, label: int):
    '''
    Returns the (row, col) centroid of a given label within a 2D segmentation slice,
    or None if the label is absent from the slice.
    '''
    mask = seg_slice == label
    if not numpy.any(mask):
        return None
    rows, cols = numpy.where(mask)
    return int(rows.mean()), int(cols.mean())

# =========================
# DEFINE FUNCTION: buildLegendPatches
# =========================
def buildLegendPatches(valid_labels: set, label_colours: dict) -> list:
    '''
    Builds a list of matplotlib Patch objects for use in a figure legend,
    one per valid EV label.
    '''
    return [mpatch.Patch(color=label_colours[l], label=f"EV {l}") for l in sorted(valid_labels)]

# =========================
# DEFINE FUNCTION: overlayFilled
# =========================
def overlayFilled(ax, seg_slice: numpy.ndarray, valid_labels: set, label_colours: dict, params, *, show_labels: bool = True):
    '''
    Overlays semi-transparent filled regions for each valid label.
    '''
    overlay = numpy.zeros((*seg_slice.shape, 4), dtype=float)
    for label in valid_labels:
        mask = seg_slice == label
        if not numpy.any(mask):
            continue
        colour = label_colours[label]
        overlay[mask, 0] = colour[0]
        overlay[mask, 1] = colour[1]
        overlay[mask, 2] = colour[2]
        overlay[mask, 3] = params.alpha_fill
    ax.imshow(overlay, interpolation="nearest")
    if not show_labels:
        return
    for label in valid_labels:
        centroid = getLabelCentroid2D(seg_slice, label)
        if centroid is not None:
            ax.text(centroid[1], centroid[0], str(label), color="white", fontsize=params.label_fontsize, ha="center", va="center", fontweight="bold")

# =========================
# DEFINE FUNCTION: overlayOutlined
# =========================
def overlayOutlined(ax, seg_slice: numpy.ndarray, valid_labels: set, label_colours: dict, params, *, show_labels: bool = True):
    '''
    Overlays contour outlines for each valid label using skimage.measure.find_contours.
    '''
    for label in valid_labels:
        mask = (seg_slice == label).astype(numpy.uint8)
        if not numpy.any(mask):
            continue
        colour = label_colours[label]
        contours = measure.find_contours(mask, level=0.5)
        for contour in contours:
            ax.plot(contour[:, 1], contour[:, 0], color=colour, linewidth=params.contour_linewidth, alpha=0.9)
        if not show_labels:
            continue
        centroid = getLabelCentroid2D(seg_slice, label)
        if centroid is not None:
            ax.text(centroid[1], centroid[0], str(label), color=colour, fontsize=params.label_fontsize, ha="center", va="center", fontweight="bold")

# =========================
# DEFINE FUNCTION: overlayBoth
# =========================
def overlayBoth(ax, seg_slice: numpy.ndarray, valid_labels: set, label_colours: dict, params, *, show_labels: bool = True):
    '''
    Overlays both semi-transparent filled regions and contour outlines.
    Calls overlayFilled then overlayOutlined so annotations appear on top of fills.
    show_labels=False suppresses the component number text (used when another layer labels components).
    '''
    overlayFilled(ax, seg_slice, valid_labels, label_colours, params, show_labels=show_labels)
    overlayOutlined(ax, seg_slice, valid_labels, label_colours, params, show_labels=show_labels)