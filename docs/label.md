# EValuator - label

## Overview
The `label` command assigns a unique integer label to each connected membrane component in a binary segmentation mask, merges components that are likely split parts of the same EV, filters out unlikely/out-of-range components, and writes the result as a labelled MRC file. It is the first step in the EValuator workflow and should be run before [`analyse`](analyse.md) and [`model`](model.md). The output labelled MRC can be passed directly to `analyse` and `model` for morphological measurements, and to `visualise overlay` for visual inspection of the results.

Labelling is performed using face-only (6-connectivity) 3D connected-component labelling, which is less prone to merging spatially adjacent but structurally separate components than the full 26-connectivity alternative.

`label` accepts either a single segmentation MRC file or a directory of segmentation MRC files (batch mode), with each file processed independently across worker processes in the latter case (see [Batch processing](../README.md#batch-processing)).

## Pipeline description
For each input file, `evaluator label`:
1. Reads the segmentation MRC and voxel size from the file header, and labels connected components.
2. Merges components whose centroid and estimated radius are consistent with being split parts of the same sphere (`--min-arc-coverage`/`--min-diameter`/`--max-diameter` do not affect this step; see [`--min-diameter`/`--max-diameter`](#--min-diameter-and---max-diameter) below for the merge tolerance parameters exposed elsewhere in `config.toml`).
3. Splits fused components: components with at least `split_min_voxels` voxels whose least-squares sphere fit fails the sphere-fit checks below (e.g. a vesicle fused to a membrane sheet) have sphere-like pieces peeled off by sequential RANSAC sphere fitting. Each piece becomes its own component with its fitted sphere; the remainder (usually the sheet) is removed unless `split_keep_remainder = true`.
4. Fits a sphere to every component (split pieces keep their RANSAC sphere) and filters out components that are not a vesicle-like shell around it:
   - sphere-to-extent ratio outside `min_sphere_extent_ratio`..`max_sphere_extent_ratio` (elongated objects and shallow patches),
   - shell fraction (voxels within `fit_tolerance_nm` of the sphere surface) below `min_shell_fraction` (sheets, thick blobs),
   - fit rmse above the larger of `max_fit_rmse_nm` and `max_fit_rmse_rel` x radius,
   - fitted sphere poking beyond a lateral (x or y) volume face by more than `max_edge_overshoot` of its diameter (vesicles cut by the volume edge; z faces are ignored because tomograms are thin in z and vesicles are flattened by the missing wedge),
   - arc coverage of the fitted sphere below `--min-arc-coverage` (kept low, as the missing wedge routinely leaves real vesicles with only partial membrane segmented).
5. Filters out components by voxel count (derived from `--min-diameter`/`--max-diameter` and the configured membrane thickness) and by bounding-box extent.
6. Deduplicates components where their fitted spheres have centres closer than `duplicate_centre_frac` x the sum of their radii, or share more than `max_sphere_overlap` of the smaller sphere's volume by keeping the component with the most voxels. Concentric pairs (centres within `merge_concentric_centre_frac` of the smaller radius, radii differing by more than `merge_concentric_radius_pct`) are presumed to be multilamellar vesicles and are kept as separate labels.
7. Relabels the retained components sequentially (1..N) and writes the result to a labelled MRC.
8. Scores the reliability of every retained component and writes a per-label table next to the labelled MRC (see [Reliability table](#reliability-table)). This is just a flag that can be used in downstream filtering.

## Usage

```
Usage: evaluator label [OPTIONS] SEGMENTATION

Arguments:
  SEGMENTATION  Path to either a single binary segmentation MRC (e.g. MemBrain-seg output) or a directory of segmentation MRC files.  [required]

Options:
  -o, --out-dir PATH        Path to output directory. The labelled MRC will be written under '.../evaluator/label/'. [default: .]
  --min-arc-coverage FLOAT  Override configuration minimum arc coverage parameter for this run.
  --min-diameter FLOAT      Override configuration minimum diameter parameter for this run.
  --max-diameter FLOAT      Override configuration maximum diameter parameter for this run.
  --z-scale FLOAT           Stretch z by this factor when fitting spheres (oblate fit; 1 = off).
  --no-compress             Write the labelled MRC uncompressed (.mrc) instead of gzip (.mrc.gz).
  -h, --help                Show this message and exit.

Batch Options:
  -j, --jobs INTEGER  Maximum parallel worker processes (default: CPU count).
```

Global verbosity options (`-v` / `-vv`) are set on the `evaluator` command itself, and should be included before the `label` subcommand:

```sh
evaluator -v label segmentation.mrc
evaluator -vv label segmentation.mrc
```

### Input

`label` accepts either a single binary segmentation MRC file or a directory containing multiple segmentation files. This is expected to be the output of [MemBrain-seg](https://github.com/teamtomo/membrain-seg), and should contain only two unique values (typically `0` and `1`). The file is read in permissive mode to accommodate minor header inconsistencies.

### Options
#### `--min-arc-coverage`
After merging, each component's coverage of the surface of its best-fit sphere is estimated (via coarse latitude/longitude binning). Components covering less than this fraction of the sphere are excluded. The default (`0.15`) is set in `config.toml` under `[label]`.

#### `--z-scale`
Optional oblate fit. The missing wedge flattens vesicles along z, so a vesicle that is 250 nm across in xy can be 110 nm in z and fail the sphere checks. With `--z-scale 1.5` the z coordinate of every segmented voxel is multiplied by 1.5 in memory before all sphere fitting (merge proxies, splitting, sphere-fit filters, arc coverage, duplicate and overlap tests), so flattened vesicles fit as spheres. The labelled volume itself is never resampled; voxels keep their labels. Distances along z count 1.5 times as much, so `fit_tolerance_nm` acts as a tighter tolerance along z. One global factor is used, so it suits data that is consistently flattened, but should be kept at `1` for isotropic data. The default is set in `config.toml` under `[label]`.

#### `--min-diameter` and `--max-diameter`
These options filter components by their equivalent sphere diameter, using the configured membrane thickness to convert diameter to an expected voxel count range. The default range (`20`-`500` nm, set in `config.toml`) is appropriate for typical EV preparations, which include small exosomes (~30-150 nm) through to larger MVB-derived vesicles (~200-500 nm). If no voxel size is present in the input MRC header, this filter is skipped and all components pass.

#### `--no-compress`
By default the labelled MRC is compressed using gzip (`.mrc.gz`). `--no-compress` writes a plain `.mrc` instead. The default is set by `compress` in `config.toml` under `[label]` (`true`), but the CLI flag will override this. Every EValuator command that reads MRC files accepts both forms.

#### Sphere-fit filter settings
Configured in `config.toml` under `[label]` (no CLI override): `fit_tolerance_nm` (default `4.0`, a voxel is on the shell if within this distance of the fitted sphere, also used for split pieces), `min_shell_fraction` (default `0.40`, `0` disables), `max_fit_rmse_nm` (default `3.5`) and `max_fit_rmse_rel` (default `0.12`; the larger allowance applies, so small thick-walled vesicles and large wavy ones both pass), `min_sphere_extent_ratio` (default `0.70`) and `max_sphere_extent_ratio` (default `1.35`, `0` disables the upper bound), `max_edge_overshoot` (default `0.05`, `1` or more disables), `edge_fragment_max_diameter_nm` (default `60`, `0` disables; a component whose bounding box touches any volume face, z included, and whose fitted diameter is below this is excluded as an edge fragment), `duplicate_centre_frac` (default `0.5`, `0` disables), `max_sphere_overlap` (default `0.35`, `1` or more disables; of two fitted spheres sharing more than this fraction of the smaller one's volume only the larger component is kept) and `z_scale` (default `1`, i.e. off; see [`--z-scale`](#--z-scale)). `--min-arc-coverage` defaults to `0.15`.

Splitting is controlled by `split_fused_components` (default `true`), `split_min_voxels` (default `100000`) and `split_keep_remainder` (default `false`). Spheres are fitted by RANSAC with locally drawn 4-point samples, up to 30 per component. A sphere must hold at least 1/200 of the sampled voxels (and 100 sampled points), cover at least 30% of its surface angularly, and have at least 25% of the voxels a fully segmented membrane of its area would give, so vesicles holding a smaller share of a very large cluster, and large vesicles with mostly missing membrane, can be missed. Splitting needs a voxel size in the MRC header and is seeded, so results are reproducible.

#### Component merge configuration settings
The merge step (centroid-proximity and radius-agreement tolerances) is controlled separately via `merge_centre_tol_factor`, `merge_radius_tol_pct`, `merge_concentric_radius_pct` and `merge_concentric_centre_frac` in `config.toml` under `[label]`; there is no CLI override for these. Pairs whose centres are within `merge_concentric_centre_frac` (default a quarter) of the smaller radius but have radii that differ by more than `merge_concentric_radius_pct` are treated as concentric membranes (MVBs, multilamellar vesicles) and are not merged. Concentric pairs with radii differing by less than this fraction are indistinguishable from split fragments, and thus merged to a single component.

## Output

The labelled MRC is written in the output directory (default: current working directory) under `evaluator/label/`, following the naming convention below:

```sh
# Output naming convention
{input filename stem}_labelled.mrc.gz

# Example: labelling tomo_seg.mrc
Labelled MRC saved to: evaluator/label/tomo_seg_labelled.mrc.gz

# With --no-compress
Labelled MRC saved to: evaluator/label/tomo_seg_labelled.mrc
```

If a file with this name already exists, a numeric suffix is appended (`tomo_seg_labelled-1.mrc.gz`, and so on).

### Labelled MRC format

The output MRC contains one integer value per voxel: `0` for background, and a unique positive integer for each connected membrane component. The voxel size from the input MRC header is preserved in the output header.

Labels are stored as `uint16` (MRC mode 6). If a volume has more than 65535 components, it is written as `float32` (mode 2) instead, so no label is truncated. Gzip compression is applied on top of either dtype. EValuator and `mrcfile` open the `.mrc.gz` file directly.

The integer label assigned to each component in the labelled MRC corresponds directly to the `label` column in the `analyse` CSV output, and to the label values used by `visualise overlay`. This is only guaranteed where the labelled MRC is used as the input to `analyse` and/or `visualise overlay`.

### Reliability table

Alongside the labelled MRC, `{stem}_labelled_reliability.csv` has one row per retained label (same label numbers as the MRC), so poorly supported fits can be flagged or filtered downstream. Columns:

Column | Meaning
-- | --
`label` | Label value in the labelled MRC
`diameter_nm` | Fitted sphere diameter (nm; voxels if the header has no voxel size)
`centre_z_vox`, `centre_y_vox`, `centre_x_vox` | Fitted sphere centre (voxels)
`n_voxels` | Voxels in the component
`rmse_nm`, `relative_rmse` | RMS distance of the component's voxels from the fitted sphere surface, and the same divided by the radius
`shell_fraction` | Fraction of voxels within `fit_tolerance_nm` of the sphere surface
`extent_ratio` | Fitted sphere diameter / largest bounding-box extent
`arc_coverage` | Fraction of the sphere surface covered (coarse latitude/longitude bins)
`support` | `n_voxels` divided by the voxels a fully segmented membrane of the fitted sphere's area would hold (membrane thickness from `[label]`)
`tier` | `ok`, `borderline` or `weak`
`reasons` | Failed criteria, `;`-separated (`rmse`, `support`, `coverage`)

The tier counts how many of three criteria fail: none is `ok`, one is `borderline`, two or more is `weak`.
- `rmse`: fit rmse above the larger of `reliability_max_rmse_nm` (default `3.0`) and `reliability_max_rmse_rel` (default `0.08`) x radius. 
- `support`: outside `reliability_min_support` (default `0.20`) to `reliability_max_support` (default `1.5`). Lower than `reliability_min_support` likely indicates missing membrane, while higher than `reliability_max_support` may indicate more voxels than a single shell (for example a dense blob, or a shell fused to other material).
- `coverage`: `arc_coverage` below `reliability_min_arc_coverage` (default `0.25`).

### Terminal output

A progress bar ("Segmentation files processed") tracks batch progress. With `-v`/`-vv`, per-file log lines report the number of components identified, merged, and retained after filtering:

```
label | 92 components identified.
label | 74 components retained after merge/filter.
```


<br>

---
<p align="right"><a href="#evaluator---label">^ Back to top</a></p>
