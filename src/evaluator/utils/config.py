'''
=======================================
EValuator: CONFIGURATION UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import tomlkit, tomllib
from dataclasses import dataclass
from importlib.resources import files 
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

# ====================
# Define configuration classes
# ====================
class _Section(BaseModel):
    model_config = ConfigDict(extra='forbid')   # raise error on additional keys (or if misstyped)


class LogConfig(_Section):
    '''Global configuration parameters for logging'''
    verbose: bool = Field(..., description='Run EValuator with increased verbosity')
    debug: bool = Field(..., description='Run EValuator with debug messages (implies verbose)')


class OutputConfig(_Section):
    '''Global configuration parameters for output files'''
    format: Literal['csv', 'json'] = 'csv'
    collate: bool = Field(True, description='After analyse and model runs, also write the per-tomogram results as one combined <command>_results_all file')


class LabelConfig(_Section):
    '''Configuration parameters for `evaluator label` command'''
    min_arc_coverage: float = Field(0.15, description='Minimum fraction of expected spherical surface a component must cover to be retained', gt=0, le=1)
    fit_tolerance_nm: float = Field(4.0, description='A voxel is on the shell of a fitted sphere (and part of a RANSAC split piece) if within this distance (nm) of its surface', gt=0)
    min_shell_fraction: float = Field(0.40, description='Minimum fraction of a component\'s voxels on its fitted sphere shell to be retained (0 disables)', ge=0, le=1)
    max_fit_rmse_nm: float = Field(3.5, description='A component is kept if its sphere-fit rmse (nm) is at most the larger of this and max_fit_rmse_rel x fitted radius', gt=0)
    max_fit_rmse_rel: float = Field(0.12, description='Relative sphere-fit rmse allowance (fraction of the fitted radius), so large vesicles with wavy membranes are not penalised', ge=0)
    min_sphere_extent_ratio: float = Field(0.70, description='Minimum fitted sphere diameter / largest bounding-box extent; a smaller ratio means an elongated object rather than a vesicle (0 = off)', ge=0)
    max_sphere_extent_ratio: float = Field(1.35, description='Maximum fitted sphere diameter / largest bounding-box extent; a larger ratio means a shallow patch rather than a vesicle (0 = off)', ge=0)
    max_edge_overshoot: float = Field(0.05, description='Maximum distance (fraction of the fitted diameter) a component\'s fitted sphere may poke beyond a lateral (x or y) volume face; larger means the vesicle is cut by the volume edge (z faces are ignored, >= 1 = off)', ge=0)
    duplicate_centre_frac: float = Field(0.5, description='Of two fitted spheres with centres closer than this fraction of the sum of their radii, only the larger component is kept (0 = off)', ge=0)
    edge_fragment_max_diameter_nm: float = Field(60.0, description='A component whose bounding box touches any volume face (z included) and whose fitted diameter is below this is treated as a fragment cut by the volume edge and excluded (0 = off)', ge=0)
    max_sphere_overlap: float = Field(0.35, description='Of two fitted spheres overlapping by more than this fraction of the smaller sphere\'s volume, only the larger component is kept (>= 1 = off)', ge=0)
    z_scale: float = Field(1.0, description='Optional oblate fit: stretch z by this factor before fitting spheres, so vesicles flattened along z by the missing wedge fit as spheres (1 = off, plain spheres; about 1.5 for strongly flattened data)', gt=0)
    reliability_max_rmse_nm: float = Field(3.0, description='Reliability flag: a retained component fails the fit criterion if its sphere-fit rmse (nm) is above the larger of this and reliability_max_rmse_rel x fitted radius', gt=0)
    reliability_max_rmse_rel: float = Field(0.08, description='Reliability flag: relative sphere-fit rmse allowance (fraction of the fitted radius) for the fit criterion', ge=0)
    reliability_min_support: float = Field(0.20, description='Reliability flag: a retained component fails the support criterion if its voxel count is below this fraction of what a fully segmented membrane of its fitted area would hold (too sparse)', ge=0)
    reliability_max_support: float = Field(1.5, description='Reliability flag: a retained component fails the support criterion if its voxel count is above this multiple of a fully segmented membrane of its fitted area (more than a single shell, e.g. a dense blob)', gt=0)
    reliability_min_arc_coverage: float = Field(0.25, description='Reliability flag: a retained component fails the coverage criterion if its arc coverage of the fitted sphere is below this', ge=0, le=1)
    split_fused_components: bool = Field(True, description='Peel sphere-like pieces (RANSAC) off large components that are not sphere-like, e.g. a vesicle fused to a membrane sheet')
    split_keep_remainder: bool = Field(False, description='Keep what is left of a split component after sphere pieces are peeled off (usually the flat sheet)')
    split_min_voxels: int = Field(100000, description='Only components with at least this many voxels are considered for splitting', ge=1)
    merge_centre_tol_factor: float = Field(0.573, description='Centroids within centre_tol_factor * (r_a + r_b) are merge candidates')
    merge_radius_tol_pct: float = Field(0.30, description='Maximum relative difference between two components\' estimated radii to be merge candidates', gt=0)
    merge_concentric_radius_pct: float = Field(0.20, description='Radii difference threshold to prevent merging concentric pairs', ge=0)
    merge_concentric_centre_frac: float = Field(0.25, description='Threshold to consider components concentric if centroids are closer than this fraction of the smaller radius', ge=0)
    minimum_diameter_nm: float = Field(20, description='Minimum component diameter (nm)')
    maximum_diameter_nm: float = Field(500, description='Maximum component diameter (nm)')
    membrane_thickness_nm: float = Field(2.6, description='Membrane thickness (nm)')
    compress: bool = Field(True, description='Write the labelled MRC gzip-compressed as <stem>_labelled.mrc.gz')
    max_workers: int | None = Field(None, description='Maximum parallel worker processes for batch input (default: CPU count)')


class ModelConfig(_Section):
    '''Configuration parameters for `evaluator model` command'''
    rmse_relative_max: float = Field(0.15, description='Maximum relative RMSE for reliability check')
    min_points: int = Field(20, description='Minimum surface points for a reliable fit')
    min_latitude_span_deg: float = Field(60, description='Minimum latitude span (deg) of surviving surface points for a reliable fit', gt=0, le=180)
    max_workers: int | None = Field(None, description='Maximum parallel worker processes for batch input (default: CPU count)')

class AnalyseConfig(_Section):
    '''Configuration parameters for `evaluator analyse` command'''
    fill_threshold: float = Field(..., description='Fill ratio threshold for labelling')
    membrane_thickness_nm: float | Literal['auto'] = Field('auto', description='Assumed membrane shell thickness (nm), used to derive outer diameter from membrane volume')
    max_workers: int | None = Field(None, description='Maximum parallel worker processes for batch input (default: CPU count)')
    # Vesicle-vs-debris QC thresholds
    qc_max_sphere_rmse_rel: float = Field(0.25, description='Max best-fit-sphere relative RMSE for a vesicle-like component', gt=0)
    qc_max_aspect_ratio: float = Field(2.5, description='Max major/minor axis ratio for a vesicle-like component', ge=1)
    qc_min_solidity: float = Field(0.10, description='Min voxel-count / convex-hull-volume ratio for a vesicle-like component', ge=0, le=1)
    qc_min_arc_coverage: float = Field(0.50, description='Min fitted-sphere surface coverage for a non-enclosed component to still count as vesicle-like', gt=0, le=1)
    qc_max_fit_points: int = Field(4000, description='Random-subsample size of component voxels used for the QC sphere fit / convex hull / arc grid', ge=4)

class PlotConfig(_Section):
    '''Configuration parameters for `evaluator plot` command'''
    default_sections: list[Literal['distributions', 'qc', 'scatter', 'correlations', 'concordance', 'reliability', 'agreement', 'compare']] = Field(default_factory=lambda: ['distributions', 'qc', 'scatter', 'correlations'], description='Sections run when --section/--all are not given')
    fill_ratio_flag_threshold: float = Field(0.05, description='closure_fill_ratio below this is flagged in qc plots')
    theme: Literal['Okabe-Ito', 'Brewer Set2', 'Viridis', 'Grayscale', 'Neon'] = Field('Okabe-Ito', description='Colour theme for figures (same themes as the explore)')
    bin_width: float = Field(25.0, ge=0, description='Histogram bin width in feature units, anchored at 0 (0 for automatic bins)')
    bin_width_overrides: dict[str, float] = Field(default_factory=lambda: {'aspect_ratio': 0.1, 'eccentricity': 0.05, 'closure_fill_ratio': 0.05, 'sphere_rmse_rel': 0.02, 'membrane_volume': 0.0, 'lumen_volume': 0.0, 'surface_area': 0.0}, description='Per-feature histogram bin widths replacing bin_width (0 for automatic bins)')
    scatter_pairs: list[tuple[str, str]] = Field(default_factory=lambda: [('equiv_diameter_nm', 'lumen_volume'), ('surface_area', 'lumen_volume'), ('aspect_ratio', 'equiv_diameter_nm')], description='(x, y) feature pairs drawn by the scatter section')

class VisualiseConfig(_Section):
    '''Configuration parameters for `evaluator visualise` command'''
    overlay_style: str = Field(..., description='Style of overlay to use (both, filled, contours)')
    n_slices: int = Field(..., description='Default number of slices in tiled panel outputs')
    fps: int = Field(..., description='Frames per second to use to use for visualise outputs')
    downsample: int = Field(..., description='Downsampling rate to use for visualise outputs')
    colourmap: str = Field(..., description='Matplotlib colourmap used to assign colours to components')
    alpha_fill: float = Field(..., description='Opacity of filled overlay regions (0-1)')
    contour_linewidth: float = Field(..., description='Line width for contour overlays (px)')
    label_fontsize: int = Field(..., description='Font size for component text annotations')
    figure_dpi: int = Field(..., description='Output image resolution (dpi)')
    diameter_column: str = Field('equiv_diameter_nm', description='Table column drawn as the diameter (an analyse column, or model_diameter_nm with --model)')
    export_scale: float = Field(3.0, gt=0, description='Export resolution as a multiple of the on-screen figure')
    max_workers: int | None = Field(None, description='Maximum parallel worker processes for batch input (default: CPU count)')


class Config(_Section):
    '''Overall EValuator configuration'''
    log: LogConfig
    output: OutputConfig = OutputConfig()
    label: LabelConfig = LabelConfig()
    model: ModelConfig = ModelConfig()
    analyse: AnalyseConfig
    plot: PlotConfig = PlotConfig()
    visualise: VisualiseConfig


@dataclass(frozen=True)
class ResolvedConfig:
    evaluator_dir: Path
    config_path: Path
    existed: bool


class ConfigError(Exception):
    '''Base class for EValuator configuration errors'''


class ConfigNotFoundError(ConfigError):
    '''Raised when an EValuator config is required but absent and autocreate is disabled'''

# ====================
# Define configuration utility helper functions
# ====================
def _default_text() -> str:
    package, name = ('evaluator', 'config.toml')
    return (files(package) / name).read_text(encoding='utf-8')

# ====================
# Define configuration utility functions
# ====================
def resolve_config(path: Path) -> ResolvedConfig:
    '''Resolve a given path to a configuration file location, based on precedence described within'''
    path = Path(path).expanduser().resolve()
    # 1: if path is to a file
    if path.is_file():
        return ResolvedConfig(evaluator_dir=path.parent, config_path=path, existed=True)
    if path.is_dir():
        # 2: if path is to evaluator directory containing config.toml
        if Path(path, 'config.toml').exists():
            return ResolvedConfig(evaluator_dir=path, config_path=Path(path, 'config.toml'), existed=True)
        # 3: if path is to a directory containing evaluator/config.toml
        if Path(path, 'evaluator/config.toml').exists():
            return ResolvedConfig(evaluator_dir=Path(path, 'evaluator'), config_path=Path(path, 'evaluator/config.toml'), existed=True)
    # 4: if path contains .toml suffix, create config path
    if path.suffix == '.toml':
        return ResolvedConfig(evaluator_dir=path.parent, config_path=path, existed=False)
    # 5: if path is to non-existent directory or a directory without evaluator/config.toml, create evaluator/config.toml
    return ResolvedConfig(evaluator_dir=Path(path, 'evaluator'), config_path=Path(path, 'evaluator/config.toml'), existed=False)

def create_default_config(target: Path) -> None:
    '''Create target (and parents) from default configuration file'''
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_default_text(), encoding='utf-8')

def read_config(config_path: Path) -> Config:
    '''Read and validate a config file'''
    try:
        data = tomllib.loads(config_path.read_text(encoding='utf-8'))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f'{config_path} is not valid TOML: {e}') from e
    try:
        return Config.model_validate(data)
    except ValidationError as e:
        raise ConfigError(f'{config_path} failed validation: {e}') from e

def load_config(output: Path, *, autocreate: bool = True) -> tuple[Config, Path]:
    '''Resolve, optionally create, then load the config for a pipeline run'''
    resolved = resolve_config(output)
    if not resolved.existed:
        if not autocreate:
            raise ConfigNotFoundError(f'No config found for {output} (expected {resolved.config_path})')
        create_default_config(resolved.config_path)
    config = read_config(resolved.config_path)
    return config, resolved.evaluator_dir

def write_params(params: BaseModel, out_dir: Path, filename: str = 'params.toml') -> Path:
    '''Write the effective parameters used for a run to out_dir'''
    out_dir.mkdir(parents=True, exist_ok=True)
    data = params.model_dump(mode='json', exclude_none=True)
    path = out_dir / filename
    path.write_text(tomlkit.dumps(data), encoding='utf-8')
    return path