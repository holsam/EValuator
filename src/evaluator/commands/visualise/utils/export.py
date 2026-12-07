'''
EValuator: static figure export with a sidecar to regenerate it
'''

# Import external dependencies
import matplotlib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from pydantic import BaseModel

# Import internal EValuator objects
from evaluator.commands.visualise.utils import render as renderutil
from evaluator.utils import mrc as mrcutil
from evaluator.utils.config import VisualiseConfig

# FORMATS: figure file formats, svg and pdf keep overlays as vector
FORMATS: tuple[str, ...] = ('png', 'svg', 'pdf')

# SIDECAR_SUFFIX: sidecar file name is the figure file name plus this
SIDECAR_SUFFIX: str = '.json'

# FigureSidecar: what is needed to draw an exported figure again
class FigureSidecar(BaseModel):
    tomogram: Path
    # None when the figure was drawn without a labelled volume (diameters from CSV centroids only)
    labelled: Path | None
    csv: Path
    # model results joined onto the analyse table, None when drawn from analyse alone
    model: Path | None = None
    # 'tomogram' value in the analyse csv that selects this figure's rows
    table_name: str
    slice: int
    layers: dict[str, bool]
    # visualise settings in force for the export, so a later config change cannot alter the figure
    params: VisualiseConfig
    # file the sidecar describes, next to the sidecar
    figure: str
    evaluator_version: str

# export_figure: draw one slice offscreen at export resolution, write it with its sidecar, return the figure path
def export_figure(scene: renderutil.Scene, z: int, layers: renderutil.Layers, params: VisualiseConfig, out_path: Path, *, tomogram: Path, labelled: Path | None, csv: Path, table_name: str, model: Path | None = None) -> Path:
    if out_path.suffix.lstrip('.') not in FORMATS:
        raise ValueError(f'unsupported figure format {out_path.suffix!r}, use one of {FORMATS!r}')
    nx = scene.tomo.shape[2]
    # export_scale times the on-screen figure, which has one image pixel per figure pixel
    fig = renderutil.render_slice(scene, z, layers, params, dpi=params.export_scale * nx / renderutil.FIG_WIDTH_IN)
    # keep text as text in svg and as embeddable fonts in pdf
    with matplotlib.rc_context({'svg.fonttype': 'none', 'pdf.fonttype': 42}):
        fig.savefig(out_path, dpi=fig.dpi, facecolor='black')
    try:
        evaluator_version = version('evaluator')
    except PackageNotFoundError:
        evaluator_version = 'unknown'
    sidecar = FigureSidecar(tomogram=tomogram.resolve(), labelled=None if labelled is None else labelled.resolve(), csv=csv.resolve(), model=None if model is None else model.resolve(), table_name=table_name, slice=z, layers=vars(layers).copy(), params=params, figure=out_path.name, evaluator_version=evaluator_version)
    # named after the full figure name so png and svg of one slice do not share a sidecar
    out_path.with_name(out_path.name + SIDECAR_SUFFIX).write_text(sidecar.model_dump_json(indent=2), encoding='utf-8')
    return out_path

# regenerate: draw the figure a sidecar describes again, over the same file unless out_dir is given
def regenerate(sidecar_path: Path, *, out_dir: Path | None = None) -> Path:
    sidecar = FigureSidecar.model_validate_json(sidecar_path.read_text(encoding='utf-8'))
    tomo, tomo_voxel_size_nm = mrcutil.readMRCFile(sidecar.tomogram)
    # mrcfile reads .mrc.gz the same as .mrc
    if sidecar.labelled is None:
        labelled, voxel_size_nm = None, tomo_voxel_size_nm
    else:
        labelled, voxel_size_nm = mrcutil.readMRCFile(sidecar.labelled)
    table = renderutil.read_table(sidecar.csv, sidecar.table_name, sidecar.model)
    scene = renderutil.make_scene(tomo, labelled, table, voxel_size_nm, sidecar.params)
    out_path = (out_dir or sidecar_path.parent) / sidecar.figure
    return export_figure(scene, sidecar.slice, renderutil.Layers(**sidecar.layers), sidecar.params, out_path, tomogram=sidecar.tomogram, labelled=sidecar.labelled, csv=sidecar.csv, table_name=sidecar.table_name, model=sidecar.model)
