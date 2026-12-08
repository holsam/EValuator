'''
=======================================
EValuator: EV MODELLING FROM LABELLED SEGMENTATION
=======================================
'''

# ====================
# Import external dependencies
# ====================
import numpy as np
from functools import partial

# ====================
# Import EValuator utilities
# ====================
from evaluator.utils import batch as batchutil
from evaluator.utils import config as confutil
from evaluator.utils import io
from evaluator.utils import mrc as mrcutil
from evaluator.utils import paths as pathutil
from evaluator.utils import results as resultsutil
from evaluator.utils.settings import lg

# ====================
# Import EValuator model utilities
# ====================
from evaluator.commands.model.utils.least_squares_fit import fit_vesicle
from evaluator.commands.model.utils.reconstruction import build_fitted_mrc

# ====================
# model_evs: orchestration logic for model command
# ====================
def model_batch(input_path, output_dir, max_workers=None, *, collate: bool | None = None, **overrides) -> None:
    '''
    Resolve input_path (file or directory) to labelled MRC files and model each in parallel, then collate the per-tomogram results unless disabled
    '''
    mrc_files = batchutil.resolve_mrc_inputs(input_path)
    config, evaluator_dir = confutil.load_config(output_dir)
    max_workers = max_workers if max_workers is not None else config.model.max_workers
    worker = partial(model_evs, output_dir=output_dir, **overrides)
    batchutil.run_batch(mrc_files, worker=worker, desc="Labelled files processed", max_workers=max_workers)
    if config.output.collate if collate is None else collate:
        collated = resultsutil.collate(evaluator_dir / "model", 'model', config.output.format)
        if collated is not None:
            lg.info("model | Collated results saved to: {}", collated)

# ====================
# model_evs: orchestration logic for individual MRC file
# ====================
def model_evs(
    input_file,
    output_dir,
    **overrides,
) -> None:
    # Load configuration file
    config, evaluator_dir = confutil.load_config(output_dir)
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.model.model_copy(update=updates)
    # Read labelled MRC file
    lg.debug(f"model | Reading input labelled MRC file...")
    labelled_data, voxel_size_nm = mrcutil.readMRCFile(input_file)
    labels = np.unique(labelled_data)
    labels = labels[labels != 0]
    # Check if only one non-zero label found and warn if so
    if len(labels) == 1 and len(np.unique(labelled_data)) == 2:
        lg.warning(f"{input_file.name}: only one non-zero label found. Ensure this is a labelled tomogram (i.e. run through evaluator label) otherwise all segmentations will be fitted as a single object.")
    records: list[dict] = []
    # Fit each labelled vesicle
    lg.info("model | Fitting {} labelled components...", len(labels))
    for label_id in labels:
        points = np.argwhere(labelled_data == label_id).astype(float)
        try:
            result = fit_vesicle(
                points,
                voxel_size_nm=voxel_size_nm,
                rmse_relative_max=params.rmse_relative_max,
                min_points=params.min_points,
                min_latitude_span_deg=params.min_latitude_span_deg,
            )
        except ValueError as exc:
            lg.warning("model | Fit failed for label {}: {}", int(label_id), exc)
            continue
        result["source_file"] = str(input_file)
        result["label_id"] = int(label_id)
        records.append(result)
    lg.info("model | {}/{} component(s) fitted", len(records), len(labels))
    # Create output directory
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "model")
    confutil.write_params(params, out_dir)
    lg.debug("model | Saving results file as {}_model_results.{}", mrcutil.mrc_stem(input_file), config.output.format)
    provenance = {
        "command": "model",
        "source_file": str(input_file),
        "n_vesicles_fitted": len(records),
        "config": config.model_dump(),
    }
    write_result = io.write_results(
        records=records,
        parameters=provenance,
        output_path=out_dir / resultsutil.per_tomo_name(mrcutil.mrc_stem(input_file), 'model'),
        output_format=config.output.format,
    )

    # Build the fitted MRC file for visualisation
    lg.debug("model | Building fitted MRC file as {}_model_fitted.mrc", mrcutil.mrc_stem(input_file))
    fitted_volume = build_fitted_mrc(
        shape=labelled_data.shape,
        fit_records=records,
        voxel_size_nm=voxel_size_nm,
    )
    mrc_out_file = out_dir / f"{mrcutil.mrc_stem(input_file)}_model_fitted.mrc"
    mrcutil.writeMRCFile(fitted_volume.astype(np.uint16), voxel_size_nm, mrc_out_file, label=mrcutil.FITTED_MRC_LABEL)
    lg.debug(f"model | Wrote fitted MRC file")
