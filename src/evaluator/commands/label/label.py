'''
=======================================
EValuator: SEGMENTATION EV LABELLING
=======================================
'''
# ====================
# Import external dependencies
# ====================
import numpy
from functools import partial
from pathlib import Path
from skimage import measure

# ====================
# Import EValuator utilities
# ====================
from evaluator.utils import batch as batchutil
from evaluator.utils import config as confutil
from evaluator.utils.settings import lg
from evaluator.utils import mrc as mrcutil
from evaluator.utils import paths as pathutil

# ====================
# Import EValuator label utilities
# ====================
from evaluator.commands.label.utils.filters import filterComponentsBySize, sphereOvershoot
from evaluator.commands.label.utils.geometric_proxies import fitSphere, estimateArcCoverage, estimateShellFraction, estimateFitRmse, ARC_COVERAGE_N_BINS
from evaluator.commands.label.utils.reliability import scoreComponents, writeReliabilityTable
from evaluator.commands.label.utils.split import splitComponents
from evaluator.commands.label.utils.merge import findMergeGroups, applyMerges, findNestedDuplicates

# ====================
# Define function: labelDtype
# ====================
def labelDtype(labelled: numpy.ndarray) -> type:
    '''
    Smallest MRC-writable dtype that holds every label value (uint16 unless labels exceed 65535).
    '''
    # float32 fallback keeps very large label counts correct; real data never reaches it
    if labelled.size == 0 or int(labelled.max()) <= numpy.iinfo(numpy.uint16).max:
        return numpy.uint16
    lg.debug(f"label | Label values exceed uint16, writing float32")
    return numpy.float32

# ====================
# Define command: label
# ====================
def label_batch(input_path, output, max_workers=None, **overrides) -> None:
    '''
    Resolve input_path (file or directory) to MRC files and labels each in parallel
    '''
    mrc_files = batchutil.resolve_mrc_inputs(input_path)
    config, _ = confutil.load_config(output)
    max_workers = max_workers if max_workers is not None else config.label.max_workers
    worker = partial(label_components, output=output, **overrides)
    batchutil.run_batch(mrc_files, worker=worker, desc="Segmentation files processed", max_workers=max_workers)

def label_components(
    segmentation,
    output,
    **overrides,
) -> None:
    '''
    Label connected components in a binary segmentation MRC and write a labelled MRC
    '''
    # Load configuration file
    config, evaluator_dir = confutil.load_config(output)
    # If CLI overrides provided:
    updates = {k: v for k, v in overrides.items() if v is not None}
    params = config.label.model_copy(update=updates)
    # Validate input MRC
    lg.debug(f"label | Validating input segmentation file...")
    if not mrcutil.validateMRCFile(segmentation):
        raise ValueError(f"{segmentation.name} is not a valid MRC file and will not be processed.")
    # Read segmentation
    lg.debug(f"label | Reading input segmentation file...")
    seg_data, voxel_size_nm = mrcutil.readMRCFile(segmentation)
    seg_data = seg_data.astype(bool)
    # Label components
    lg.info(f"label | Labelling connected components...")
    labelled, n_components = mrcutil.labelComponents(seg_data)
    n_initial = n_components
    lg.info(f"label | {n_components} components identified.")

    # Step 1: merge split components (geometric proxies only)
    lg.debug(f"label | Merging split components...")
    z_stretch = numpy.array([params.z_scale, 1.0, 1.0])  # flattened vesicles fit as spheres once z is stretched
    component_points = {c.label: c.coords * z_stretch for c in measure.regionprops(labelled)}
    merge_groups = findMergeGroups(
        component_points,
        centre_tol_factor=params.merge_centre_tol_factor,
        radius_tol_pct=params.merge_radius_tol_pct,
        concentric_radius_pct=params.merge_concentric_radius_pct,
        concentric_centre_frac=params.merge_concentric_centre_frac,
    )
    labelled = applyMerges(labelled, merge_groups)
    n_merge_groups_merged = sum(1 for group in merge_groups if len(group) > 1)
    n_after_merge = len(numpy.unique(labelled)) - 1

    # Step 2: split fused components (large and not sphere-like): peel sphere-like pieces off with RANSAC
    n_split_components = 0
    n_split_pieces = 0
    piece_spheres = {}
    if params.split_fused_components and voxel_size_nm is not None:
        lg.debug(f"label | Splitting fused components...")
        candidates = []
        for component in measure.regionprops(labelled):
            if component.area < params.split_min_voxels:
                continue
            points = component.coords * z_stretch
            centre, radius = fitSphere(points)
            if _sphereFitFailure(points, centre, radius, voxel_size_nm, params) is not None:
                candidates.append(component.label)
        labelled, split_map, piece_spheres = splitComponents(
            labelled, candidates, voxel_size_nm,
            min_diameter_nm=params.minimum_diameter_nm,
            max_diameter_nm=params.maximum_diameter_nm,
            tolerance_nm=params.fit_tolerance_nm,
            min_arc_coverage=params.min_arc_coverage,
            membrane_thickness_nm=params.membrane_thickness_nm,
            keep_remainder=params.split_keep_remainder,
            z_scale=params.z_scale,
        )
        n_split_components = len(split_map)
        n_split_pieces = sum(len(v) for v in split_map.values())
        for original, pieces in split_map.items():
            lg.info(f"label | Component {original} | Split into {len(pieces)} sphere-like piece(s); remainder {'kept' if params.split_keep_remainder else 'removed'}.")

    # Step 3: edge, sphere-fit and arc-coverage filters (post-merge, post-split)
    lg.debug(f"label | Applying edge, sphere-fit and arc-coverage filters...")
    n_excluded_edge = 0
    n_excluded_fit = {}
    n_excluded_arc_coverage = 0
    n_excluded_arc_coverage_size_floor = 0
    fitted = {}
    for component in measure.regionprops(labelled):
        # split pieces carry their fitted sphere; everything else gets a least-squares fit
        points = component.coords * z_stretch
        centre, radius = piece_spheres.get(component.label) or fitSphere(points)
        failure = _sphereFitFailure(points, centre, radius, voxel_size_nm, params)
        if failure is not None:
            lg.info(f"label | Component {component.label} | Sphere fit failed ({failure}; fitted diameter {2 * radius * (voxel_size_nm or 1.0):.0f}, centre {numpy.round(centre).astype(int).tolist()}) — excluding.")
            n_excluded_fit[failure.split(' ')[0]] = n_excluded_fit.get(failure.split(' ')[0], 0) + 1
            labelled[labelled == component.label] = 0
            continue
        overshoot = sphereOvershoot(centre, radius, labelled.shape)
        if overshoot > params.max_edge_overshoot:
            lg.info(f"label | Component {component.label} | Fitted sphere (diameter {2 * radius * (voxel_size_nm or 1.0):.0f}, centre {numpy.round(centre).astype(int).tolist()}) extends {overshoot:.2f} of its diameter beyond a lateral volume face (limit {params.max_edge_overshoot}) — excluding (cut by the volume edge).")
            n_excluded_edge += 1
            labelled[labelled == component.label] = 0
            continue
        # small component touching any volume face (z included) is a fragment cut by the edge
        diameter_nm = 2 * radius * (voxel_size_nm or 1.0)
        if params.edge_fragment_max_diameter_nm > 0 and diameter_nm < params.edge_fragment_max_diameter_nm and _touchesFace(component.bbox, labelled.shape):
            lg.info(f"label | Component {component.label} | Fitted diameter {diameter_nm:.0f} nm and touches a volume face — excluding (edge fragment).")
            n_excluded_edge += 1
            labelled[labelled == component.label] = 0
            continue
        coverage = estimateArcCoverage(points, centre, radius)
        if coverage < params.min_arc_coverage:
            max_possible_coverage = min(component.area, ARC_COVERAGE_N_BINS) / ARC_COVERAGE_N_BINS
            size_floor = max_possible_coverage < params.min_arc_coverage
            reason = "size floor (too few voxels to reach threshold)" if size_floor else "incomplete coverage"
            lg.info(f"label | Component {component.label} | Arc coverage {coverage:.2f} below threshold ({params.min_arc_coverage}) — excluding ({reason}; fitted diameter {2 * radius * (voxel_size_nm or 1.0):.0f}, centre {numpy.round(centre).astype(int).tolist()}).")
            n_excluded_arc_coverage += 1
            if size_floor:
                n_excluded_arc_coverage_size_floor += 1
            labelled[labelled == component.label] = 0
            continue
        fitted[component.label] = (centre, radius, int(component.area))

    # Step 4: size/extent filter
    lg.debug(f"label | Applying size filter...")
    n_before_size_filter = len(numpy.unique(labelled)) - 1
    labelled = filterComponentsBySize(
        labelled,
        voxel_size_nm,
        minimum_diameter_nm=params.minimum_diameter_nm,
        maximum_diameter_nm=params.maximum_diameter_nm,
        membrane_thickness_nm=params.membrane_thickness_nm,
    )
    n_excluded_size = n_before_size_filter - (len(numpy.unique(labelled)) - 1)

    # Step 5: drop duplicates (fitted spheres sharing a centre describe one object)
    survivors = {label_id: fitted[label_id] for label_id in numpy.unique(labelled) if label_id != 0}
    duplicates = findNestedDuplicates(survivors, params.duplicate_centre_frac, params.max_sphere_overlap, params.merge_concentric_radius_pct, params.merge_concentric_centre_frac)
    for label_id in duplicates:
        lg.info(f"label | Component {label_id} | Fitted sphere duplicates or overlaps a larger component — excluding (duplicate).")
        labelled[labelled == label_id] = 0
    n_excluded_duplicate = len(duplicates)

    surviving_labels = sorted(int(l) for l in numpy.unique(labelled) if l != 0)
    remapped = numpy.zeros_like(labelled)
    for new_id, old_id in enumerate(surviving_labels, start=1):
        remapped[labelled == old_id] = new_id
    labelled = remapped
    n_components = len(surviving_labels)
    lg.info(f"label | {n_components} components retained after merge/filter.")

    # Step 6: score every retained component's reliability (flags only, nothing more is excluded)
    reliability = scoreComponents(labelled, {new_id: fitted[old_id] for new_id, old_id in enumerate(surviving_labels, start=1)}, voxel_size_nm, params)
    tier_counts = {tier: sum(1 for row in reliability if row['tier'] == tier) for tier in ('ok', 'borderline', 'weak')}

    # Build output path
    lg.debug(f"label | Creating output directory structure...")
    out_dir = pathutil.generate_command_output_dir(evaluator_dir, "label")
    confutil.write_params(params, out_dir)
    stem = mrcutil.mrc_stem(segmentation)
    suffix = mrcutil.MRC_GZ_SUFFIX if params.compress else '.mrc'
    out_file = pathutil.unique_path(out_dir, f"{stem}_labelled", suffix)

    # Write labelled MRC
    lg.debug(f"label | Writing labelled MRC to {out_file.name}...")
    mrcutil.writeMRCFile(labelled.astype(labelDtype(labelled)), voxel_size_nm, out_file, compress=params.compress)
    lg.info(f"label | Finished labelling.")

    # Write per-file exclusion tally (visible at warning for non-interactive batch runs)
    tally = (
        f"components identified: {n_initial}\n"
        f"merge groups merged (>1 component): {n_merge_groups_merged}\n"
        f"components after merge: {n_after_merge}\n"
        f"components split (RANSAC): {n_split_components} into {n_split_pieces} pieces\n"
        f"excluded as cut by a volume face: {n_excluded_edge}\n"
        f"excluded by sphere-fit filter: {sum(n_excluded_fit.values())} ({', '.join(f'{k} {v}' for k, v in sorted(n_excluded_fit.items())) or 'none'})\n"
        f"excluded by arc-coverage filter: {n_excluded_arc_coverage}\n"
        f"excluded by size/extent filter: {n_excluded_size}\n"
        f"excluded as duplicates: {n_excluded_duplicate}\n"
        f"components retained: {n_components}\n"
        f"reliability tiers: {tier_counts['ok']} ok, {tier_counts['borderline']} borderline, {tier_counts['weak']} weak\n"
    )
    tally_file = out_file.with_name(f"{mrcutil.mrc_stem(out_file)}_exclusions.txt")
    tally_file.write_text(tally)
    writeReliabilityTable(reliability, out_file.with_name(f"{mrcutil.mrc_stem(out_file)}_reliability.csv"))
    lg.warning(
        f"label | {segmentation.name}: {n_initial} identified -> {n_components} retained; "
        f"{n_excluded_edge} excluded as cut by a volume face; "
        f"{sum(n_excluded_fit.values())} excluded by sphere-fit filter; "
        f"{n_excluded_arc_coverage} excluded by arc-coverage filter ({n_excluded_arc_coverage_size_floor} too small to reach threshold), "
        f"{n_excluded_size} excluded by size filter; "
        f"{n_excluded_duplicate} excluded as duplicates; "
        f"reliability {tier_counts['ok']} ok / {tier_counts['borderline']} borderline / {tier_counts['weak']} weak; "
        f"tally written to {tally_file.name}."
    )

# ====================
# Define function: _touchesFace
# ====================
def _touchesFace(bbox: tuple[int, ...], shape: tuple[int, ...], margin: int = 2) -> bool:
    '''
    Whether a bounding box (skimage order: mins then maxes) lies within margin voxels of any volume face
    '''
    ndim = len(shape)
    return any(bbox[i] <= margin or shape[i] - bbox[i + ndim] <= margin for i in range(ndim))

# ====================
# Define function: _sphereFitFailure
# ====================
def _sphereFitFailure(coords: numpy.ndarray, centre: numpy.ndarray, radius: float, voxel_size_nm: float | None, params) -> str | None:
    '''
    Why a component is not a vesicle-like shell around its fitted sphere (extent ratio, shell fraction or fit rmse), or None if it passes
    '''
    # voxel units when the header has no voxel size
    scale = voxel_size_nm or 1.0
    extent = float(numpy.max(coords.max(axis=0) - coords.min(axis=0) + 1))
    ratio = 2 * radius / extent if extent > 0 else 0.0
    if params.max_sphere_extent_ratio > 0 and ratio > params.max_sphere_extent_ratio:
        return f"extent ratio {ratio:.2f} above {params.max_sphere_extent_ratio}"
    if ratio < params.min_sphere_extent_ratio:
        return f"extent ratio {ratio:.2f} below {params.min_sphere_extent_ratio}"
    shell_fraction = estimateShellFraction(coords, centre, radius, params.fit_tolerance_nm / scale)
    if shell_fraction < params.min_shell_fraction:
        return f"shell fraction {shell_fraction:.2f} below {params.min_shell_fraction}"
    rmse_nm = estimateFitRmse(coords, centre, radius) * scale
    allowed_nm = max(params.max_fit_rmse_nm, params.max_fit_rmse_rel * radius * scale)
    if rmse_nm > allowed_nm:
        return f"rmse {rmse_nm:.1f} nm above {allowed_nm:.1f} nm"
    return None
