# EValuator - test suite

## Contents
- [Overview](#overview)
- [Test suite structure](#test-suite-structure)
- [Test data](#test-data)
- [Running the tests](#running-the-tests)
    - [Running with coverage report](#running-with-coverage-report)
- [Test suite files](#test-suite-files)
  - [conftest.py — shared session fixtures](#conftestpy--shared-session-fixtures)
  - [unit/conftest.py — shared unit fixtures](#unitconftestpy--shared-unit-fixtures)
  - [unit/analyse\_unit\_test.py](#unitanalyse_unit_testpy)
  - [unit/batch\_unit\_test.py](#unitbatch_unit_testpy)
  - [unit/config\_unit\_test.py](#unitconfig_unit_testpy)
  - [unit/display\_unit\_test.py](#unitdisplay_unit_testpy)
  - [unit/io\_unit\_test.py](#unitio_unit_testpy)
  - [unit/label\_unit\_test.py](#unitlabel_unit_testpy)
  - [unit/model\_unit\_test.py](#unitmodel_unit_testpy)
  - [unit/mrc\_unit\_test.py](#unitmrc_unit_testpy)
  - [unit/paths\_unit\_test.py](#unitpaths_unit_testpy)
  - [unit/plot\_unit\_test.py](#unitplot_unit_testpy)
  - [unit/results\_unit\_test.py](#unitresults_unit_testpy)
  - [unit/explore\_unit\_test.py](#unitexplore_unit_testpy)
  - [integration/analyse\_integration\_test.py](#integrationanalyse_integration_testpy)
  - [integration/config\_integration\_test.py](#integrationconfig_integration_testpy)
  - [integration/label\_integration\_test.py](#integrationlabel_integration_testpy)
  - [integration/model\_integration\_test.py](#integrationmodel_integration_testpy)
  - [integration/plot\_integration\_test.py](#integrationplot_integration_testpy)
  - [cli/cli\_test.py](#clicli_testpy)

## Overview
The EValuator test suite uses [pytest](https://docs.pytest.org) and [pytest-cov](https://pytest-cov.readthedocs.io) and is organised into three sections:
- **Unit tests:** fast, in-memory tests for individual functions.
    - Most use small numpy arrays or point clouds constructed inline in fixtures/helpers, so no MRC files are read or written.
    - These cover measurement/geometry/filtering/IO helpers, MRC utilities, path utilities, the batch-processing helper, the pydantic-based configuration system, visualisation display utilities, label merge/geometric-proxy heuristics, the model least-squares fitting and reconstruction code, the plot command's input resolution and R dispatch logic, and the explore command's helpers.
- **Integration tests:** tests that call top-level command functions (`label_components`, `analyse`, `model_evs`, `run_plot`) and pipeline-level config handling.
    - Most are called against real MRC files on disk (via the synthetic test data described in [Test data](#test-data) below) and assert on the content of the output files or directories.
    - `integration/plot_integration_test.py` additionally requires `Rscript` on `PATH` and is skipped automatically when it is absent.
- **CLI tests:** lightweight tests using `typer.testing.CliRunner` that verify argument parsing, option validation, and exit codes.
    - These do not duplicate pipeline logic covered by integration tests.

## Test suite structure
```
tests/
  conftest.py                            # session-scoped fixtures for synthetic MRC files
  data/
    generate_test_data.py                # synthetic MRC file generator
    test_tomogram.mrc                    # generated on first run; cached
    test_segmentation.mrc                # generated on first run; cached
    test_segmentation_labelled.mrc       # generated on first run; cached
  unit/
    conftest.py                          # module-scoped small array fixtures
    analyse_unit_test.py                 # unit tests for commands/analyse/utils/*
    batch_unit_test.py                   # unit tests for utils/batch.py
    config_unit_test.py                  # unit tests for utils/config.py & commands/config/*
    display_unit_test.py                 # unit tests for commands/visualise/utils/display.py
    label_unit_test.py                   # unit tests for commands/label/utils/*
    model_unit_test.py                   # unit tests for commands/model/utils/*
    mrc_unit_test.py                     # unit tests for utils/mrc.py
    paths_unit_test.py                   # unit tests for utils/paths.py
    plot_unit_test.py                    # unit tests for commands/plot/*
    explore_unit_test.py                  # unit tests for commands/explore/utils/*
  integration/
    analyse_integration_test.py          # integration tests for analyse
    config_integration_test.py           # integration tests for pipeline-level config resolution
    label_integration_test.py            # integration tests for label_components
    model_integration_test.py            # integration tests for model_evs
    plot_integration_test.py             # integration tests for run_plot (skipped without Rscript)
  cli/
    cli_test.py                          # CLI argument and exit code tests for every subcommand
```

## Test data
### Description
Integration tests require synthetic MRC files, which can be reproducibly generated by `tests/data/generate_test_data.py`. The script is deterministic (using a seeded random number generator), so files will be identical across runs.

| File | Shape (Z, Y, X) | Voxel size | Content |
|---|---|---|---|
| `test_tomogram.mrc` | 300 x 682 x 960 | 5.36 Å (0.536 nm) | Float32 greyscale cryo-ET-like volume |
| `test_segmentation.mrc` | 300 x 682 x 960 | 5.36 Å (0.536 nm) | Float32 binary mask with 4 hollow spherical shells (as would be produced by MemBrain-seg)|

The shells (simulating EVs) are placed with `seed=42` and `N_EVS=4`, with outer radii uniformly drawn from 40–120 voxels (42.9–128.6 nm outer diameter) and a fixed shell thickness of 10 voxels (~5.4 nm). Non-overlap between EVs is enforced by the generator (via a further shell-thickness gap added on top of touching-radius separation) so shells remain distinct connected components during labelling. A third cached file, `test_segmentation_labelled.mrc`, is produced by running `label_components` on the segmentation and is cached alongside the other files. The tomograms are constructed using the following contrast schema:
- **Background:** correlated Gaussian noise (sigma=1.2 vox), to mimic the texture of amorphous vitreous ice
- **Gradient:** low-frequency YX intensity ramp, simulating ice thickness variation across the field of view
- **Membranes:** elevated density (+1.8 above background), simulating natural electron density of lipid bilayers
- **Lumen:** slightly attenuated density (-0.3), to simulate an aqueous vesicle interior less dense than surrounding ice
- **PSF smoothing:** light Gaussian smoothing (sigma=0.5 vox) to reduce sharp density steps at membrane boundaries


### Generation
The session-scoped `synthetic_mrc_files` fixture in `tests/conftest.py` checks whether the files exist at the start of a test session and generates them if they are absent. Each file is approximately 780 MB (float32, 300 x 682 x 960 x 4 bytes), so generation takes several minutes and requires ~2 GB of free disk space. Subsequent runs will reuse the cached files and will be significantly faster.

Synthetic MRC files can be generated manually using non-default generator parameters (e.g. number of EVs, random number generator seed is adjusted) using:
```sh
uv run tests/data/generate_test_data.py --n-evs [int] --seed [int]
```

## Running the tests
Install the test suite dependencies (`pytest` and `pytest-cov`):
```sh
uv sync --group dev
```
Then run one of the following:

```sh
# Run the full test suite
uv run pytest

# Run only unit tests
uv run pytest tests/unit/

# Run integration and CLI tests
uv run pytest tests/integration/ tests/cli/

# Run full test suite with verbose output
uv run pytest -v
```

### Running with coverage report
`pytest` is configured (via `[tool.pytest.ini_options]` in `pyproject.toml`) to always run with `--cov=evaluator --cov-report=term-missing`, so a plain `uv run pytest` already prints a coverage summary. To additionally generate an HTML report:
```sh
uv run pytest --cov=evaluator --cov-report=term-missing --cov-report=html
```
The HTML report will be written to `htmlcov/`. Open `htmlcov/index.html` in a browser to inspect line-level coverage.


<br>

---
<p align="right"><a href="#evaluator---test-suite">^ Back to top</a></p>

## Test suite files

### `conftest.py`
Contains shared session fixtures.

<details>
<summary>Fixtures</summary>

| Fixture | Scope | Description |
|---|---|---|
| `synthetic_mrc_files` | session | Generates (or locates) `test_tomogram.mrc` and `test_segmentation.mrc`. Returns `[tomo_path, seg_path]`. |
| `tomo_path` | session | Path to `test_tomogram.mrc`. |
| `seg_path` | session | Path to `test_segmentation.mrc`. |
| `labelled_path` | session | Runs `label_components` on the segmentation (once per session) and caches the result in `tests/data/test_segmentation_labelled.mrc`. Returns the path. |

</details>
<br>

### `unit/conftest.py`
Contains small array fixtures for unit tests.

<details>
<summary>Fixtures</summary>

| Fixture | Scope | Description |
|---|---|---|
| `hollow_sphere_vol` | module | `(80, 80, 80)` boolean volume with a single hollow sphere: centre (40, 40, 40), r_outer=20, r_inner=12, shell thickness 8 vox. |
| `labelled_sphere_vol` | module | Integer-labelled version of `hollow_sphere_vol` (background=0, sphere=1) using 6-connectivity. |
| `sphere_regionprops` | module | `skimage.measure.RegionProperties` for the single sphere component. Used in tests of `measureAxes`, `measureMembraneVolumeDiameter`, etc. |

Module-level constants `VOX_NM_SMALL`, `SMALL_VOL_SHAPE`, `CENTRE`, `R_OUTER`, `R_INNER` are also defined here and imported directly by `unit/analyse_unit_test.py` for analytic comparisons.

</details>
<br>

### `unit/analyse_unit_test.py`
Tests for functions in `evaluator.commands.analyse.utils.filtering`, `evaluator.commands.analyse.utils.geometry`, `evaluator.commands.analyse.utils.io`, `evaluator.commands.analyse.utils.measurement`, and the vesicle-vs-debris QC helpers.

<details>
<summary>Test Descriptions</summary>

#### `TestShellVolume`
| Test | What it checks |
|---|---|
| `test_solid_sphere_when_thickness_exceeds_radius` | When membrane thickness ≥ r_outer, r_inner clamps to 0 and the volume equals a solid sphere. |
| `test_thin_shell_value` | Manual analytic calculation for a representative shell (diameter=100 nm, voxel=0.536 nm, thickness=10 vox). |
| `test_larger_diameter_gives_larger_volume` | `shellVolume` is strictly increasing in diameter. |
| `test_returns_positive` | Output is always positive for valid inputs. |

#### `TestMorphologicalDilation`
| Test | What it checks |
|---|---|
| `test_fills_single_missing_voxel` | A voxel removed from the shell surface is restored by `morphologicalDilation`. |
| `test_all_original_voxels_preserved` | No existing True voxels are removed by the dilation. |
| `test_returns_bool_array` | Output dtype is boolean. |
| `test_same_shape` | Output shape equals input shape. |

#### `TestCheckEnclosed`
| Test | What it checks |
|---|---|
| `test_hollow_sphere_is_enclosed` | A complete spherical shell is classified as enclosed above the default threshold (0.05). |
| `test_flat_plane_is_not_enclosed` | A flat slab with no interior is not enclosed. |
| `test_fill_ratio_bounded` | `fill_ratio` lies in (0, 1]. |
| `test_fill_ratio_reflects_interior_fraction` | For r_outer=20, r_inner=12: fill_ratio ≈ 12^3/20^3 ≈ 0.216, within ±0.03. |
| `test_high_threshold_flips_classification` | Setting threshold just above the actual fill_ratio changes `is_enclosed` from True to False. |
| `test_empty_volume_not_enclosed` | An all-False volume returns `is_enclosed=False` and `fill_ratio=0.0`. |

#### `TestMeasureMembraneVolumeDiameter`
| Test | What it checks |
|---|---|
| `test_volume_equals_voxel_count_at_scale_one` | At scale=1.0, `membrane_volume` equals the raw voxel count. |
| `test_volume_scales_cubically` | `volume_nm3 = volume_vox x scale^3`. |
| `test_diameter_is_positive` | `equiv_diameter_nm` is always positive. |
| `test_diameter_plausible_for_sphere` | For r_outer=20, r_inner=12 at scale=1, equiv_diameter falls in 30–45 vox. |

#### `TestMeasureLumenVolume`
| Test | What it checks |
|---|---|
| `test_enclosed_sphere_has_positive_lumen` | Interior volume > 0 for a hollow sphere. |
| `test_lumen_close_to_analytic_interior` | Discrete lumen ≈ (4/3)πxr_inner^3 within 5%. |
| `test_flat_plane_has_zero_lumen` | A flat slab (no enclosed space) gives lumen=0. |
| `test_lumen_scales_cubically` | `lumen_nm3 = lumen_vox x scale^3`. |

#### `TestComputeSurfaceArea`
| Test | What it checks |
|---|---|
| `test_returns_positive` | Surface area is positive for a non-empty shell. |
| `test_not_nan` | Surface area is not NaN for a valid shell. |
| `test_magnitude_close_to_analytic` | Marching cubes total (inner + outer surfaces) ≈ 4π(r_outer^2 + r_inner^2) within 15%. |
| `test_scales_with_voxel_size_squared` | `sa_nm2 = sa_vox x voxel_size_nm^2`. |
| `test_none_voxel_size_returns_voxel_units` | When `voxel_size_nm=None`, a valid positive area is returned. |
| `test_empty_volume_returns_nan` | An all-zero volume returns NaN (marching cubes finds no surface). |

#### `TestDeriveAxes`
| Test | What it checks |
|---|---|
| `test_identity_tensor_returns_ones` | Identity inertia tensor → all inv_sqrt = 1. |
| `test_diagonal_tensor_known_values` | Diagonal [1, 4, 9] → inv_sqrt = [1.0, 0.5, 0.333]. |
| `test_zero_eigenvalue_gives_zero_not_inf` | A zero eigenvalue yields 0.0 in inv_sqrt, not NaN or Inf. |
| `test_output_is_descending` | Output array is in descending order (smallest eigenvalue → largest inv_sqrt). |
| `test_symmetric_tensor_gives_equal_axes` | An isotropic tensor gives three equal inv_sqrt values. |

#### `TestMeasureAxes`
| Test | What it checks |
|---|---|
| `test_sphere_major_approx_equals_minor` | For a spherical shell, `major_axis ≈ minor_axis` within 10%. |
| `test_major_geq_minor` | `major_axis >= minor_axis` always holds. |
| `test_both_axes_positive` | Both axes are strictly positive. |

#### `TestMeasureEccentricityAspectRatio`
| Test | What it checks |
|---|---|
| `test_perfect_sphere_eccentricity_zero` | Equal axes → eccentricity = 0. |
| `test_perfect_sphere_aspect_ratio_one` | Equal axes → aspect_ratio = 1. |
| `test_elongated_eccentricity_between_zero_and_one` | Elongated shape → 0 < eccentricity < 1. |
| `test_elongated_aspect_ratio_greater_than_one` | Elongated shape → aspect_ratio > 1. |
| `test_aspect_ratio_exact_value` | major=30, minor=10 → aspect_ratio=3.0. |
| `test_zero_minor_axis_gives_nan_aspect_ratio` | Division by zero → NaN. |
| `test_zero_major_axis_gives_nan_eccentricity` | Zero major axis → NaN. |

#### `TestSphereFitResidual`
| Test | What it checks |
|---|---|
| `test_round_shell_low_residual` | A clean spherical shell's fit residual is < 0.15. |
| `test_flat_sheet_high_residual` | A flat sheet of points (non-spherical) gives residual > 0.25. |
| `test_degenerate_returns_nan` | Fewer than the minimum required points returns NaN rather than raising. |
| `test_max_fit_points_subsamples_but_stays_accurate` | Subsampling via `max_fit_points` on a large point cloud stays low-residual and within 0.05 of the unsampled result. |

#### `TestArcCoverage`
| Test | What it checks |
|---|---|
| `test_full_sphere_high_coverage` | A full-sphere point cloud gives arc coverage > 0.8. |
| `test_small_patch_low_coverage` | A single polar-cap patch gives arc coverage < 0.5. |
| `test_degenerate_returns_nan` | A near-empty point set returns NaN rather than raising. |

#### `TestClassifyVesicle`
| Test | What it checks |
|---|---|
| `test_clean_round_component` | A component with good metrics passes with no flags. |
| `test_elongated_tube_flagged` | An aspect ratio above threshold fails with an `aspect_ratio` flag. |
| `test_open_low_coverage_flagged` | A non-enclosed component with low arc coverage fails with `open_shell`. |
| `test_open_but_high_coverage_passes` | A non-enclosed component with high arc coverage still passes. |
| `test_too_small` | A component below the minimum voxel count fails with `too_small`. |
| `test_nan_metric_is_flagged_not_passed` | A NaN sphere-fit RMSE metric fails (flagged) rather than passing silently. |
| `test_threshold_override_flips_result` | Tightening `qc_max_aspect_ratio` flips a previously-passing component to fail. |

#### `TestSaveResults`
| Test | What it checks |
|---|---|
| `test_one_file_per_tomogram` | Results are written as one file per tomogram. |
| `test_returns_every_row_as_dataframe` | The return value holds every row across tomograms. |
| `test_dotted_stem_is_kept` | A tomogram stem containing a `.` is kept intact in the file name. |
| `test_csv_format_writes_a_sidecar_per_file` | CSV output writes a `<stem>.params.toml` sidecar per file. |
| `test_provenance_records_source_file` | Each row records the file it came from. |

</details>
<br>

### `unit/batch_unit_test.py`
Tests for `evaluator.utils.batch`.

<details>
<summary>Test Descriptions</summary>

#### `TestResolveMrcInputs`
| Test | What it checks |
|---|---|
| `test_resolve_mrc_inputs_single_file` | A single valid MRC file path resolves to a one-item list containing itself. |
| `test_resolve_mrc_inputs_directory` | A directory resolves to the sorted list of `*.mrc` files it contains. |
| `test_resolve_mrc_inputs_drops_invalid` | Files that fail `validateMRCFile` are excluded from the resolved list. |
| `test_resolve_mrc_inputs_empty_dir_logs_error` | An empty/no-valid-file directory resolves to an empty list. |

#### `TestRunBatch`
| Test | What it checks |
|---|---|
| `test_run_batch_all_succeed` | `run_batch` applies `worker` to every input and collects all results. |
| `test_run_batch_partial_failure_skips` | A worker that raises on one input is skipped; results for the other inputs are still returned. |
| `test_run_batch_empty_input` | An empty input list returns an empty result list without error. |

</details>
<br>

### `unit/config_unit_test.py`
Tests for `evaluator.utils.config`, `evaluator.commands.config.utils.edit.edit_config`, and `evaluator.commands.config.cli`.

<details>
<summary>Test Descriptions</summary>

#### `TestSchema`
| Test | What it checks |
|---|---|
| `test_packaged_default_validates` | The packaged `evaluator/config.toml` validates against the `Config` pydantic model. |
| `test_all_schema_sections_in_default` | Every top-level `Config` field has a matching table in the packaged default file. |
| `test_unknown_key_raises` | An unrecognised key in a section raises `ValidationError` (`extra='forbid'`). |
| `test_missing_required_field_raises` | Omitting a required field (`analyse.fill_threshold`) raises `ValidationError`. |
| `test_label_config_type_coercion` | An int supplied for a float field (`fill_threshold`) is coerced to `float` without error. |

#### `TestResolveConfig`
| Test | What it checks |
|---|---|
| `test_returns_resolved_config_dataclass` | `resolve_config` returns a `ResolvedConfig` instance. |
| `test_tilde_expansion` | A `~/`-prefixed path is expanded against `$HOME` before resolution. |
| `test_resolver_does_not_mutate_filesystem` | Resolving a non-existent path leaves the filesystem unchanged. |

#### `TestResolveConfigPrecedence`
| Test | What it checks |
|---|---|
| `test_rule1_existing_file` | An explicit existing `.toml` file path is used directly (`existed=True`). |
| `test_rule1_file_with_arbitrary_name` | Rule 1 applies regardless of the file's basename. |
| `test_rule2_directory_contains_config_toml_directly` | A directory containing `config.toml` directly resolves to that file. |
| `test_rule2_beats_rule3_when_both_present` | Rule 2 (`<dir>/config.toml`) takes precedence over rule 3 (`<dir>/evaluator/config.toml`) when both exist. |
| `test_rule3_directory_contains_evaluator_subdir` | A directory containing `evaluator/config.toml` resolves to that nested file. |
| `test_rule4_nonexistent_toml_path` | A non-existent `.toml` path resolves to itself with `existed=False`, without creating it. |
| `test_rule5_nonexistent_directory_path` | A non-existent non-`.toml` path resolves to `<path>/evaluator/config.toml` with `existed=False`. |

#### `TestCreateDefaultConfig`
| Test | What it checks |
|---|---|
| `test_creates_file_and_parents` | `create_default_config` creates the target file and any missing parent directories. |
| `test_content_matches_packaged_default` | Written content is byte-for-byte identical to the packaged `evaluator/config.toml`. |
| `test_idempotent_overwrite` | Calling twice overwrites silently without raising. |
| `test_comments_preserved` | The written file retains at least one `#` comment line. |

#### `TestReadConfig`
| Test | What it checks |
|---|---|
| `test_valid_file_returns_config` | A well-formed config file returns a `Config` instance. |
| `test_invalid_toml_raises_config_error` | Malformed TOML raises `ConfigError` matching "not valid TOML". |
| `test_schema_invalid_content_raises_config_error` | Schema-invalid but TOML-valid content raises `ConfigError` matching "failed validation". |
| `test_unknown_key_raises_config_error` | An unrecognised key raises `ConfigError`. |
| `test_raises_config_error_not_bare_pydantic` | Callers never see a raw `ValidationError` — only `ConfigError`. |

#### `TestLoadConfig`
| Test | What it checks |
|---|---|
| `test_autocreates_when_absent` | `load_config` creates `evaluator/config.toml` on first use and returns a valid `Config`. |
| `test_returns_evaluator_dir` | The returned `evaluator_dir` is `<root>/evaluator`. |
| `test_reuses_existing_config` | An existing config file is loaded rather than recreated. |
| `test_autocreate_false_raises_when_absent` | `autocreate=False` raises `ConfigNotFoundError` when no file exists. |
| `test_autocreate_false_succeeds_when_present` | `autocreate=False` succeeds when the file already exists. |
| `test_autocreated_file_is_valid` | The autocreated file itself validates on a subsequent `load_config` call. |
| `test_no_editor_opens_on_autocreate` | Autocreation during a pipeline run never calls `click.edit`. |

#### `TestWriteParams`
| Test | What it checks |
|---|---|
| `test_creates_params_toml` | `write_params` creates `params.toml` in the given directory. |
| `test_custom_filename` | A custom `filename` argument is honoured. |
| `test_output_is_valid_toml` | The written file parses as valid TOML. |
| `test_values_match_params` | Written values match the source `AnalyseConfig` instance. |
| `test_cli_override_is_captured` | A `model_copy(update=...)` override is reflected in the written file. |
| `test_creates_output_dir_if_absent` | The target directory is created if it does not already exist. |
| `test_overwrites_on_second_call` | A second call cleanly overwrites the previous `params.toml`. |

#### `TestEditConfigEditor`
| Test | What it checks |
|---|---|
| `test_calls_click_edit_with_file_path` | Non-stepwise `edit_config` calls `click.edit(filename=...)` once with the config path. |
| `test_warns_but_does_not_raise_on_invalid_result` | If the editor leaves invalid TOML, a warning is printed to stderr but no exception is raised. |
| `test_no_warning_on_valid_result` | No warning is printed when the editor produces valid content. |

#### `TestEditConfigStepwise`
| Test | What it checks |
|---|---|
| `test_unchanged_values_preserve_comments` | Accepting every default in stepwise mode leaves `#` comments intact. |
| `test_changed_scalar_is_written` | A changed scalar value (`minimum_diameter_nm`) is written to the file. |
| `test_other_values_unchanged_when_one_edited` | Editing one field leaves sibling fields (`maximum_diameter_nm`) unchanged. |
| `test_invalid_value_aborts_without_writing` | A schema-invalid response raises and leaves the original file byte-for-byte unchanged. |
| `test_no_candidate_file_left_on_abort` | The `.toml.candidate` scratch file is cleaned up after a validation failure. |

#### `TestOutputCollate`
| Test | What it checks |
|---|---|
| `test_defaults_to_true` | The `collate` output setting defaults to `True`. |
| `test_shipped_default_config_has_the_key` | The shipped default config file contains the `collate` key. |

#### `TestPlotConfig`
| Test | What it checks |
|---|---|
| `test_default_construction` | Default `PlotConfig()` has `default_sections=['distributions', 'qc', 'scatter']` and `fill_ratio_flag_threshold=0.05`. |
| `test_extra_key_forbidden` | An unrecognised keyword argument raises `ValidationError`. |
| `test_invalid_section_name_rejected` | An unrecognised section name in `default_sections` raises `ValidationError`. |
| `test_packaged_config_toml_has_plot_section` | The packaged `config.toml`'s `[plot]` table round-trips through `Config.model_validate`. |

#### `TestQCAndReliabilityConfig`
| Test | What it checks |
|---|---|
| `test_analyse_qc_defaults` | `AnalyseConfig` defaults: `qc_max_sphere_rmse_rel=0.25`, `qc_max_aspect_ratio=2.5`, `qc_min_solidity=0.10`, `qc_min_arc_coverage=0.50`, `qc_max_fit_points=4000`. |
| `test_qc_max_fit_points_lower_bound` | `qc_max_fit_points` below its minimum raises `ValidationError`. |
| `test_model_min_latitude_span_default_and_bounds` | `ModelConfig().min_latitude_span_deg` defaults to 60; values outside (0, 180) raise `ValidationError`. |
| `test_packaged_config_toml_round_trips_new_keys` | The packaged `config.toml`'s `qc_max_fit_points` and `min_latitude_span_deg` round-trip through `Config.model_validate`. |

</details>
<br>

### `unit/display_unit_test.py`
Tests for utility functions in `evaluator.commands.visualise.utils.display`.

<details>
<summary>Test Descriptions</summary>

#### `TestNormaliseArray`
| Test | What it checks |
|---|---|
| `test_output_in_unit_interval` | Output values lie in [0, 1]. |
| `test_constant_array_returns_zeros` | A constant array returns an all-zero array (avoids division by zero). |
| `test_output_range_for_random_array` | Output values lie in [0, 1] for random input. |
| `test_output_shape_preserved` | Output shape equals input shape. |
| `test_percentile_clipping_suppresses_outliers` | A single extreme outlier does not collapse contrast across the rest of the array. |

#### `TestAssignLabelColours`
| Test | What it checks |
|---|---|
| `test_returns_one_colour_per_label` | Colour dict has exactly one entry per label. |
| `test_keys_match_input_labels` | Dict keys equal the input label set. |
| `test_values_are_rgba_tuples` | Each value is a length-4 tuple (RGBA). |
| `test_single_label` | Works correctly for a single-label input. |

#### `TestGetLabelCentroid2D`
| Test | What it checks |
|---|---|
| `test_returns_centroid_for_present_label` | Returns correct (row, col) centroid for a 3x3 block. |
| `test_returns_none_for_absent_label` | Returns `None` when the label is not present in the slice. |
| `test_centroid_is_integer_tuple` | Returned values are Python `int` instances. |
| `test_single_voxel_centroid` | A single-voxel label returns its own position. |

</details>
<br>

### `unit/io_unit_test.py`
Tests for `evaluator.utils.io`.

<details>
<summary>Test Descriptions</summary>

#### `TestWriteResults`
| Test | What it checks |
|---|---|
| `test_dotted_stem_is_kept_json` | A stem containing a `.` is not truncated when the `.json` suffix is added. |
| `test_dotted_stem_is_kept_csv` | The same for csv, with the sidecar named `<stem>.params.toml`. |
| `test_two_csv_files_keep_separate_params` | Two csv results in one directory each read back their own parameters. |
| `test_none_parameters_are_dropped_for_csv` | `None` values (for example `max_workers`) no longer break TOML encoding. |
| `test_json_round_trip` | Records and parameters written as JSON read back unchanged. |
| `test_legacy_shared_params_sidecar_still_read` | A csv with no per-file sidecar falls back to a shared `params.toml`. |

</details>
<br>

### `unit/label_unit_test.py`
Tests for `evaluator.commands.label.utils.geometric_proxies`, `evaluator.commands.label.utils.filters`, `evaluator.commands.label.utils.split`, `evaluator.commands.label.utils.merge`, `evaluator.commands.label.utils.reliability` and the `_touchesFace` helper in `evaluator.commands.label.label`.

<details>
<summary>Test Descriptions</summary>

#### `TestEstimateArcCoverage`
| Test | What it checks |
|---|---|
| `test_full_sphere_near_one` | A full-sphere point cloud gives arc coverage > 0.9. |
| `test_single_cap_below_threshold` | A single 20°-half-angle spherical cap gives arc coverage < 0.4. |
| `test_two_opposing_arcs_combined_exceeds_either_alone` | Combining two opposing caps yields higher coverage than either cap alone. |
| `test_empty_points_returns_zero` | An empty point array returns coverage 0.0 without raising. |

#### `TestFindMergeGroups`
| Test | What it checks |
|---|---|
| `test_split_pair_same_source_merges` | Two opposing caps from the same underlying sphere are grouped together. |
| `test_separate_vesicles_not_merged` | Two well-separated spheres remain in separate singleton groups. |
| `test_chain_merge_transitive` | Three collinear, mutually-adjacent spheres transitively merge into one group. |

#### `TestApplyMerges`
| Test | What it checks |
|---|---|
| `test_voxel_count_preserved` | Merging two labels reassigns all voxels to the first label; total voxel count is unchanged. |
| `test_group_of_one_is_noop` | A merge group containing a single label leaves the volume unchanged. |

#### `TestSphereFit`
| Test | What it checks |
|---|---|
| `test_fit_recovers_centre_and_radius` | The least-squares fit recovers the centre and radius of a full sphere surface. |
| `test_fit_locates_shallow_cap` | The fit recovers the radius from a shallow cap. |
| `test_rmse_zero_on_surface_high_on_sheet` | Fit rmse is near zero on the surface and large on a flat sheet. |

#### `TestEstimateShellFraction`
| Test | What it checks |
|---|---|
| `test_sphere_surface_near_one` | Points on a sphere surface give a shell fraction > 0.9. |
| `test_solid_ball_low` | Points filling a solid ball give a shell fraction < 0.6. |
| `test_empty_points_returns_zero` | An empty point array returns 0.0 without raising. |

#### `TestSphereOvershoot`
| Test | What it checks |
|---|---|
| `test_inside_volume_is_zero` | A sphere wholly inside the volume has zero overshoot. |
| `test_flush_with_face_is_zero_and_cut_sphere_positive` | A sphere flush with a lateral face is zero; one centred on the face is 0.5 of its diameter. |
| `test_z_faces_ignored` | Poking beyond a z face is not counted. |

#### `TestFindNestedDuplicates`
| Test | What it checks |
|---|---|
| `test_concentric_keeps_larger_component` | An off-centre nested sphere is dropped, keeping the larger component. |
| `test_separate_spheres_kept_and_disabled_when_zero` | Distant spheres are kept, and `centre_frac = 0` disables the rule. |
| `test_overlap_pruning` | Heavily overlapping equal spheres are pruned, merely touching ones are not, and `max_overlap = 1` disables the rule. |
| `test_concentric_multilamellar_pair_kept` | A concentric pair with clearly different radii is kept; a same-radius repeat is dropped. |

#### `TestOverlapFraction`
| Test | What it checks |
|---|---|
| `test_limits` | Disjoint spheres give 0, a contained sphere gives 1, and a known partial overlap matches the lens formula. |

#### `TestTouchesFace`
| Test | What it checks |
|---|---|
| `test_touching_and_interior` | Bounding boxes within the margin of any face (z included) touch; interior ones do not. |

#### `TestClassifyReliability`
| Test | What it checks |
|---|---|
| `test_tier_counts_failed_criteria` | No failed criterion is `ok`, one is `borderline` with its reason, two or more is `weak`. |
| `test_rmse_allowance_scales_with_radius_and_support_has_an_upper_bound` | The same rmse passes on a large vesicle and fails on a small one, and support above the upper bound fails. |
| `test_unknown_support_is_not_a_failure` | A missing support value (no voxel size) does not count as a failure. |

#### `TestScoreComponents`
| Test | What it checks |
|---|---|
| `test_full_shell_ok_and_cap_flagged` | A full hollow sphere shell is `ok` with the right diameter; a small cap of another sphere is flagged for coverage. |
| `test_table_written_with_all_columns` | The CSV is written with every column and one row per component. |

#### `TestSplitComponents`
| Test | What it checks |
|---|---|
| `test_peels_sphere_off_flat_sheet` | A hollow sphere shell on a flat sheet is peeled into its own piece with the fitted centre and radius close to truth, and the remainder is removed by default. |
| `test_no_sphere_leaves_component_untouched` | A flat sheet with no sphere-like piece is left unchanged and nothing is reported as split. |

</details>
<br>

### `unit/model_unit_test.py`
Tests for `evaluator.commands.model.utils.least_squares_fit` and `evaluator.commands.model.utils.reconstruction.build_fitted_mrc`.

<details>
<summary>Test Descriptions</summary>

#### `TestFitSphereLeastSquares`
| Test | What it checks |
|---|---|
| `test_recovers_known_centre_and_radius` | A clean sphere point cloud recovers its true centre/radius within 0.5, with rmse < 0.5. |
| `test_too_few_points_raises` | Fewer than the minimum required points raises `ValueError`. |
| `test_rmse_increases_with_noise` | A noisier point cloud gives a higher fit RMSE than a clean one. |

#### `TestFitEllipsoid`
| Test | What it checks |
|---|---|
| `test_recovers_known_radii_axis_aligned` | An axis-aligned ellipsoid recovers its true (sorted) radii and centre. |
| `test_too_few_points_returns_none` | Too few points (n=8) returns `None` rather than raising. |
| `test_degenerate_flat_points_returns_none` | A flat ring of points (degenerate quadric) returns `None`. |

#### `TestFitVesicleModelSelection`
| Test | What it checks |
|---|---|
| `test_perfect_sphere_selects_sphere` | A clean spherical point cloud is classified `chosen_model` starting with `'sphere'`, with `radii`/`orientation` both `None`. |
| `test_elongated_off_axis_selects_ellipsoid` | An elongated ellipsoid rotated 90° off the beam axis is classified `'ellipsoid'` with populated `radii`/`orientation`. |
| `test_elongated_along_beam_axis_selects_sphere_beam_axis` | An elongated ellipsoid whose major axis lies along the beam (z) axis is classified `'sphere (beam-axis)'` (elongation along the beam is indistinguishable from a sphere and treated as a guard case). |
| `test_insufficient_points_for_ellipsoid_defaults_to_sphere` | Between 4–8 points is too few to attempt an ellipsoid fit; falls back to `'sphere'` with `bic_ellipsoid=None`. |
| `test_degenerate_ellipsoid_fit_falls_back_to_sphere` | A degenerate (flat-ring) ellipsoid fit falls back to `'sphere (degenerate)'`. |
| `test_raises_for_fewer_than_min_sphere_points` | Fewer than the minimum sphere-fit points raises `ValueError`. |
| `test_output_contains_expected_keys` | The result dict contains all expected keys (`chosen_model`, `centre`, `radius`, `radii`, `orientation`, `rmse_nm`, `bic_sphere`, `bic_ellipsoid`, `reliability`, `beam_axis`, `sphere_fit`, `ellipsoid_fit`). |

#### `TestFitVesicleReliability`
| Test | What it checks |
|---|---|
| `test_good_sphere_passes_gate` | A well-sampled, low-noise sphere passes all reliability sub-checks (`rmse_ok`, `count_ok`, `span_ok`) and is `is_reliable=True`. |
| `test_low_point_count_fails_gate` | Fewer than 20 points fails `count_ok` and therefore `is_reliable`. |
| `test_narrow_latitude_band_fails_gate` | A ~20° latitude band of points fails `span_ok` (under the 60° span threshold). |
| `test_span_threshold_is_configurable` | Lowering `min_latitude_span_deg` lets a narrow band that would otherwise fail `span_ok` pass. |
| `test_noisy_points_fail_rmse_gate` | Noise comparable to the sphere radius fails `rmse_ok`. |

#### `TestBuildFittedMRC`
| Test | What it checks |
|---|---|
| `test_default_excludes_unreliable` | By default, only records with `reliability.is_reliable=True` are rasterised into the output volume. |
| `test_include_unreliable_flag_includes_all` | `include_unreliable=True` rasterises unreliable records too. |
| `test_output_shape_matches_input` | Output volume shape matches the requested shape. |
| `test_output_dtype_uint16` | Output array dtype is `uint16`. |
| `test_sphere_voxel_count_matches_analytic` | Rasterised sphere voxel count ≈ (4/3)πr³ within 10%. |
| `test_ellipsoid_voxel_count_matches_analytic` | Rasterised ellipsoid voxel count ≈ (4/3)π·a·b·c within 10%. |
| `test_empty_records_returns_all_zero_volume` | An empty records list returns an all-zero volume of the requested shape. |
| `test_vesicle_crossing_volume_edge_is_clipped` | A sphere centred near the volume boundary is rasterised but clipped to fewer voxels than its full analytic volume. |
| `test_vesicle_entirely_outside_volume_is_skipped` | A centre far outside the volume bounds is skipped, leaving an all-zero volume. |
| `test_non_finite_centre_is_skipped_not_raised` | A NaN centre coordinate is skipped rather than raising. |
| `test_rotated_ellipsoid_bounding_box_not_clipped` | An arbitrarily-rotated ellipsoid's bounding box is sized correctly so its rasterised voxel count matches the analytic volume within 10%. |

</details>
<br>

### `unit/export_unit_test.py`
Tests for `evaluator.commands.visualise.utils.export`. Only the sidecar `model` field rows are listed here.

<details>
<summary>Test Descriptions</summary>

#### `TestSidecarModel`
| Test | What it checks |
|---|---|
| `test_sidecar_without_model_loads_with_none` | A sidecar with no `model` field loads with `model=None`. |
| `test_old_sidecar_json_without_model_still_validates` | A sidecar written before the `model` field existed still validates. |

</details>
<br>

### `unit/gui_unit_test.py`
Tests for `evaluator.commands.visualise.gui`. Only the directory-source row is listed here.

<details>
<summary>Test Descriptions</summary>

#### `TestSources`
| Test | What it checks |
|---|---|
| `test_lists_tomograms_from_a_directory_of_per_tomogram_files` | `list_sources` lists one tomogram per per-tomogram analyse file in a directory. |

</details>
<br>

### `unit/mrc_unit_test.py`
Tests for `evaluator.utils.mrc` — MRC file I/O and component labelling.

<details>
<summary>Test Descriptions</summary>

#### `TestValidateMRCFile`

| Test | What it checks |
|---|---|
| `test_valid_mrc_returns_true` | A well-formed MRC file returns True. |
| `test_text_file_returns_false` | A plain text file returns False. |
| `test_nonexistent_path_returns_false` | A path that does not exist returns False. |
| `test_empty_file_returns_false` | A zero-byte file returns False. |

#### `TestReadMRCFile`

| Test | What it checks |
|---|---|
| `test_shape_preserved` | The data array shape matches what was written. |
| `test_voxel_size_converted_to_nm` | 5.36 Å header value is returned as 0.536 nm. |
| `test_zero_voxel_size_returns_none` | A header with voxel_size=0.0 returns `None`. |
| `test_data_values_preserved` | Pixel values are preserved through write/read. |

#### `TestWriteMRCFile`

| Test | What it checks |
|---|---|
| `test_roundtrip_data` | Data values survive write → read. |
| `test_roundtrip_voxel_size` | Voxel size survives write → read. |
| `test_none_voxel_size_reads_back_as_none` | Writing `None` voxel size leaves the header at 0.0. |
| `test_creates_file` | The output file is created on disk. |

#### `TestLabelComponents`

| Test | What it checks |
|---|---|
| `test_two_isolated_voxels_give_two_components` | Two well-separated voxels produce two components. |
| `test_diagonal_touch_is_separate_under_6_connectivity` | Voxels sharing only a corner are separate under 6-connectivity. |
| `test_face_adjacent_voxels_are_one_component` | Voxels sharing a face are one component. |
| `test_empty_volume_gives_zero_components` | An all-False volume produces n=0 and an all-zero label array. |
| `test_labels_are_consecutive_integers_from_one` | Label integers run from 1 to n with no gaps. |
| `test_hollow_sphere_is_single_component` | The 8-voxel-thick unit conftest sphere is one connected component under 6-connectivity. |

</details>
<br>

### `unit/paths_unit_test.py`
Tests for `evaluator.utils.paths` — output directory creation and unique file naming.

<details>
<summary>Test Descriptions</summary>

#### `TestGenerateCommandOutputDir`
| Test | What it checks |
|---|---|
| `test_creates_expected_subdirectory` | Returns path `<evaluator_dir>/<command>/` and creates it. |
| `test_creates_label_subdirectory` | Same for the `label` command. |
| `test_creates_visualise_subdirectory` | Same for the `visualise` command. |
| `test_idempotent_on_existing_correct_path` | Two calls return the same path. |
| `test_does_not_raise_if_directory_already_exists` | `exist_ok=True` is enforced. |

#### `TestCheckUniqueFileName`

| Test | What it checks |
|---|---|
| `test_label_constructs_correct_name` | `<stem>_overlay-<style>.<fmt>` naming for the `label` command. |
| `test_label_increments_on_conflict` | Conflict appends `-1` to the label output filename. |
| `test_visualise_constructs_correct_name` | `<stem>_<vis_out>.<fmt>` naming for the `visualise` command. |
| `test_visualise_isoview_name` | Correct name for isometric view output. |

#### `TestUniquePath`
| Test | What it checks |
|---|---|
| `test_free_name_is_returned_as_is` | A free `<stem><suffix>` path is returned unchanged. |
| `test_counter_is_inserted_before_a_compound_suffix` | The `-N` counter goes before a compound suffix such as `.mrc.gz`. |

</details>
<br>

### `unit/plot_unit_test.py`
Tests for `evaluator.commands.plot.plot.run_plot`, `evaluator.commands.plot.utils.dispatch`, and `evaluator.commands.plot.utils.input`.

<details>
<summary>Test Descriptions</summary>

#### `TestPlotUtilsInput`
| Test | What it checks |
|---|---|
| `test_analyse_only` | A single analyse CSV (no sheet) resolves to one `PlotRun` with `sample_id='sample'`. |
| `test_model_only` | A single model JSON (no sheet) resolves to one `PlotRun` with only `model_path` set. |
| `test_both_present` | Both an analyse CSV and a model JSON given directly resolve into a single combined `PlotRun`. |
| `test_csv_suffix_never_treated_as_sheet` | A `.csv` file is never sniffed as a sample sheet, even with sheet-like headers (only `.tsv`/`.txt` are). |
| `test_analyse_sheet_only` | A `.tsv` sample sheet of analyse paths resolves to one `PlotRun` per row, `multi_run=True`. |
| `test_model_sheet_only` | A sample sheet of model paths resolves `model_path` per row and leaves `analyse_path=None`. |
| `test_both_sheets_joined_on_sample_id` | Separate analyse and model sheets are joined on `sample_id` into combined runs; the analyse sheet path is returned as `sheet_path`. |
| `test_replicate_parsed_as_int` | A `replicate` column value is parsed as `int` on the resulting `PlotRun`. |
| `test_missing_sample_id_column_raises` | A sheet without a `sample_id` column raises `ValueError`. |
| `test_analyse_only_gives_core_sections` | With only analyse data, `available_sections` returns `['distributions', 'qc', 'scatter']`. |
| `test_model_only_gives_no_sections` | With only model data (no analyse), no section is currently runnable. |
| `test_analyse_and_model_adds_concordance` | Having both analyse and model data adds `'concordance'` to the available sections. |
| `test_single_group_excludes_compare` | With only one distinct `group` value, `'compare'` is excluded even in multi-run mode. |
| `test_multiple_groups_adds_compare` | Multiple distinct `group` values in multi-run mode adds `'compare'`. |
| `test_single_run_mode_never_adds_compare` | `'compare'` is never available when `multi_run=False`, regardless of group values. |

#### `TestPlotUtilsData`
| Test | What it checks |
|---|---|
| `test_load_analyse_accepts_a_directory_of_per_tomogram_files` | `load_analyse` reads a directory of per-tomogram files, one stem per file. |
| `test_load_model_accepts_a_directory_and_adds_size_column` | `load_model` reads a directory and adds the size column (2 × radius). |

#### `TestPlotUtilsDispatch`
| Test | What it checks |
|---|---|
| `test_explicit_path_that_exists` | An explicit, existing Rscript path is returned unchanged. |
| `test_explicit_path_missing_raises` | An explicit, non-existent Rscript path raises `RscriptNotFoundError`. |
| `test_falls_back_to_path_lookup` | With no explicit path, `resolve_rscript` falls back to `shutil.which('Rscript')`. |
| `test_not_on_path_raises` | If `Rscript` is not found on `PATH`, `RscriptNotFoundError` is raised. |
| `test_builds_expected_command` | `dispatch` invokes `subprocess.run` with `[rscript, <script path ending in the given .R file>, *args]`, with all args stringified. |
| `test_nonzero_exit_raises_rscript_error_with_stderr` | A non-zero subprocess exit code raises `RscriptError` containing the captured stderr. |
| `test_zero_exit_does_not_raise` | A zero exit code does not raise. |

#### `TestPlot`
| Test | What it checks |
|---|---|
| `test_requested_but_unrunnable_section_is_skipped` | Requesting `'concordance'` with only `--analyse` given (no model) is skipped without dispatching. |
| `test_all_sections_runs_every_runnable_section` | `all_sections=True` with only analyse data dispatches `distributions.R`, `qc.R`, and `scatter.R`. |
| `test_qc_passes_fill_ratio_threshold_as_fourth_arg` | The `qc` section's dispatch args include the configured `fill_ratio_flag_threshold` (default 0.05) as the 4th positional arg. |
| `test_section_failure_is_not_fatal` | One section raising `RscriptError` does not prevent other requested sections from running. |
| `test_existing_section_dir_skipped_without_overwrite` | Re-running the same section without `overwrite=True` does not re-dispatch. |
| `test_overwrite_reruns_existing_section` | `overwrite=True` re-dispatches a section whose output directory already exists. |
| `test_index_md_lists_completed_sections` | `evaluator/plot/index.md` lists each completed section directory. |
| `test_params_toml_written` | `evaluator/plot/params.toml` is written and contains the resolved `fill_ratio_flag_threshold`. |

</details>
<br>

### `unit/render_unit_test.py`
Tests for `evaluator.commands.visualise.utils.render`. Only the rows added for the model diameter work are listed here.

<details>
<summary>Test Descriptions</summary>

#### `TestLoadComponents`
| Test | What it checks |
|---|---|
| `test_non_finite_diameter_is_skipped` | A component with a non-finite diameter gets no circle; `load_components` returns `[]`. |

#### `TestReadTable`
| Test | What it checks |
|---|---|
| `test_model_adds_fitted_diameter_and_masks_unreliable_fits` | `model_diameter_nm` is 2 × radius for reliable fits and NaN for unreliable ones. |
| `test_model_without_rows_for_the_tomogram_raises` | A model file with no rows for the tomogram raises `ValueError` (`no model rows`). |
| `test_directory_reads_only_the_matching_tomogram_file` | With a directory of per-tomogram files, only the matching tomogram's file is read. |
| `test_missing_stem_in_directory_raises_no_rows` | A directory with no file for the tomogram raises `ValueError` (`no rows`). |

</details>
<br>

### `unit/results_unit_test.py`
Tests for `evaluator.utils.results`.

<details>
<summary>Test Descriptions</summary>

#### `TestNormalise`
| Test | What it checks |
|---|---|
| `test_analyse_gets_stem` | The `stem` column is the tomogram name with known pipeline suffixes removed. |
| `test_model_gets_label_tomogram_stem_and_diameter` | Model frames gain `label`, `tomogram`, `stem` and `model_diameter_nm` while keeping `label_id` and `source_file`. |
| `test_missing_key_columns_do_not_raise` | A frame without the key columns is returned unchanged. |

#### `TestLoadResults`
| Test | What it checks |
|---|---|
| `test_directory_concatenates_per_tomogram_files` | A directory of per-tomogram files loads as one frame with a `stem` column. |
| `test_stem_filter_reads_only_that_file` | With `stem=` only that tomogram's file is opened. |
| `test_model_frame_is_flattened` | Nested model records load as `reliability.is_reliable` and similar columns. |
| `test_legacy_combined_csv_keeps_booleans` | A legacy combined analyse CSV loads with boolean columns as booleans. |
| `test_file_path_read_directly_and_stem_filtered` | A single file is read directly and can be filtered by stem. |
| `test_per_tomogram_files_win_over_collated_file` | A directory holding both reads the per-tomogram files only. |
| `test_directory_without_results_raises` | An empty directory raises `FileNotFoundError`. |
| `test_unknown_stem_gives_empty_frame` | A stem with no file gives an empty frame, not an error. |

#### `TestFindResults`
| Test | What it checks |
|---|---|
| `test_maps_tomogram_stem_to_file` | Per-tomogram files are keyed by tomogram stem, including dotted stems. |
| `test_newest_format_wins_for_one_stem` | When a stem has both a json and a csv file the newer one is used. |
| `test_combined_file_maps_every_stem_to_itself` | A legacy combined file maps each stem it holds to itself. |
| `test_empty_directory` | No results gives an empty mapping. |

#### `TestCollate`
| Test | What it checks |
|---|---|
| `test_writes_every_per_tomogram_row` | The collated file holds every row and records the source files. |
| `test_none_when_directory_holds_no_per_tomogram_files` | Nothing to collate returns `None`. |
| `test_rerun_does_not_double_count_its_own_output` | The collated file is never read back as input. |
| `test_includes_files_from_earlier_runs` | Collation covers the whole directory, not just the latest run. |
| `test_csv_collation_round_trips_through_load_results` | A collated csv loads back with the same rows. |

#### `TestJoin`
| Test | What it checks |
|---|---|
| `test_join_matches_on_stem_and_label_and_counts_unmatched` | Analyse and model rows join on `(stem, label)` with unmatched counts on each side. |
| `test_attach_masks_unreliable_and_unmatched` | The fitted diameter is empty for unreliable fits and unmatched rows. |
| `test_attach_keeps_row_count_with_duplicate_model_rows` | Duplicate model rows do not multiply analyse rows. |

</details>
<br>

### `unit/explore_unit_test.py`
Tests for `evaluator.commands.explore.utils.*`.

<details>
<summary>Test Descriptions</summary>

#### `TestPrettyColumn`
| Test | What it checks |
|---|---|
| `test_unit_suffix_becomes_parenthesised` | A trailing `_nm` token renders as a `(nm)` unit suffix. |
| `test_acronyms_kept_uppercase` | `bic`/`rmse` tokens stay upper-case. |
| `test_dotted_path_flattened` | `a.b_c` splits on both `.` and `_`. |
| `test_only_first_alpha_char_capitalised` | Only the first alphabetic character is upper-cased. |
| `test_single_token` | A one-word name is title-cased. |
| `test_no_alpha_returns_input_joined` | A name with no letters is returned space-joined without error. |

#### `TestJoinAnalyseModel`
| Test | What it checks |
|---|---|
| `test_outer_merge_on_label` | `analyse.label` joins `model.label_id` correctly. |
| `test_include_column_added_true` | The join adds an `include` column defaulting to `True`. |
| `test_include_seeded_from_is_vesicle_like` | When present, an `is_vesicle_like` analyse column seeds the `include` flag instead of defaulting to `True`. |
| `test_analyse_only` | With no model frame, analyse rows pass through and `label` is in both name sets. |
| `test_model_only_has_label_column` | With no analyse frame, the model rows carry a `label` column. |
| `test_no_frames_returns_empty_frame_with_include` | With no frames, an empty frame with an `include` column is returned. |

#### `TestTheme`
| Test | What it checks |
|---|---|
| `test_default_theme_when_unset` | With empty session state, `active()` resolves the Okabe-Ito default palette. |
| `test_light_chrome_defaults` | Light Streamlit theme → white scene/paper background. |
| `test_dark_chrome_defaults` | Dark Streamlit theme → `#0E1117` background, `#FAFAFA` font. |
| `test_named_theme_selected` | A theme name in session state selects that theme. |
| `test_per_colour_override_wins` | Per-colour overrides beat the named theme; untouched keys still resolve. |
| `test_unknown_theme_falls_back_per_key` | An unrecognised theme name resolves entirely from the default's keys. |
| `test_empty_override_value_ignored` | Empty string / empty list overrides are ignored. |

#### `TestPlotHelpers`
| Test | What it checks |
|---|---|
| `test_find_col_first_substring_match` | `find_col` returns the first column containing a needle, else `None`. |
| `test_numeric_columns_excludes_ids_and_flags` | `label`/`include` and non-numeric columns are excluded. |
| `test_axis_kwargs_ratio_locks_unit_range` | A column bounded in [0, 1] locks the axis range to [0, 1] with 0.2 ticks. |
| `test_axis_kwargs_small_integer_span` | A small-span integer column gets `{'tickformat': 'd', 'dtick': 1}`. |
| `test_axis_kwargs_wide_integer_span` | A wide integer span gets an integer `dtick` of ~span/6. |
| `test_axis_kwargs_constant_series_is_empty` | A column with <2 distinct values gets no axis hints. |
| `test_axis_kwargs_float_span_untouched` | A non-ratio float column gets no forced range. |
| `test_selected_labels_from_dict_event` | Dict-style selection events yield the set of vesicle labels. |
| `test_selected_labels_from_none` | A `None` event yields the empty set. |
| `test_selected_labels_ignores_nan_customdata` | NaN `customdata` points are dropped. |

#### `TestPlotBuilders`
| Test | What it checks |
|---|---|
| `test_feature_scatter_highlights_selection` | Selected vesicles are painted with the active highlight colour. |
| `test_distribution_fixed_bin_size_anchored_at_zero` | An explicit `bin_size` produces fixed-width bins anchored at 0. |
| `test_distribution_auto_bins_when_size_omitted` | No `bin_size` → 30 auto bins. |
| `test_concordance_returns_figure_when_columns_present` | `concordance` returns a figure when a radius and a diameter column exist. |
| `test_concordance_none_without_radius` | `concordance` returns `None` when no radius column is present. |
| `test_concordance_analyse_column_choice_sets_x_title` | An explicit `analyse_col` drives the x-axis title. |
| `test_concordance_analyse_options` | Only `equiv_diameter`/`major_axis_diameter` columns are offered as x-axis options. |
| `test_reliability_colours_by_is_reliable` | Points are coloured by the `is_reliable` flag (reliable vs unreliable role colours). |
| `test_reliability_none_without_rmse_column` | `reliability` returns `None` when no RMSE column is present. |
| `test_use_theme_swaps_active_colours` | `use_theme` swaps the module-level `ACTIVE` colours used by subsequent builders. |

#### `TestMesh`
| Test | What it checks |
|---|---|
| `test_point_cloud_trace_uses_nonzero_voxels` | The point-cloud trace contains one marker per non-zero voxel. |
| `test_point_cloud_trace_downsamples_before_count` | `downsample` strides the volume before extracting points. |
| `test_point_cloud_trace_caps_at_max_points` | Point count is capped at `MAX_SCATTER_POINTS`. |
| `test_label_mesh_traces_one_per_label` | One marching-cubes surface per non-zero label id. |
| `test_label_mesh_skips_tiny_components` | Components smaller than `MIN_LABEL_VOXELS` are skipped. |
| `test_label_mesh_vertices_in_xyz_order` | Vertices are reordered from (Z, Y, X) array order to (X, Y, Z) screen order. |
| `test_dim_trace_recolours_only_when_highlighted` | `dim_trace` recolours to the highlight colour only when not dimmed. |

#### `TestCanonicalStem`
| Test | What it checks |
|---|---|
| `test_tomo_stem_strips_known_suffix_runs` | `tomo_stem` strips known `_denoised`/`.denoised`/`_labelled`/`_seg`/`_labelled_model_fitted`/`_labelled_model_results` suffixes (and directory prefixes) down to the bare tomogram stem, across a range of filenames. |

#### `TestGalleryScan`
| Test | What it checks |
|---|---|
| `test_default_stage_dirs_finds_common_names` | Stage directories are guessed from common subfolder names; absent stages resolve to `None`. |
| `test_scan_returns_one_result_set_per_stem` | `scan_stage_dirs` returns one `ResultSet` per discovered stem. |
| `test_scan_populates_paths_and_counts` | Labelled/fitted/analyse paths and `n_vesicles`/`n_reliable` are populated from a full result tree. |
| `test_scan_counts_labels_when_no_model` | With no model output, `n_vesicles` is counted from the labelled MRC and `n_reliable` is `None`. |
| `test_scan_denoised_raw_attaches_to_same_stem` | A `raw/<stem>_denoised.mrc` file is attached to the same result set as `labelled/<stem>_labelled.mrc` via the shared canonical stem. |
| `test_scan_empty_root_returns_nothing` | An empty root yields no result sets. |
| `test_scan_finds_per_tomogram_analyse_file` | With no collated analyse file, a per-tomogram analyse file is found and its vesicles counted. |
| `test_midslice_preview_is_uint8_2d` | The mid-slice preview is a 2D `uint8` image in [0, 255]. |
| `test_midslice_preview_label_mode_normalises_by_max` | Label mode normalises by the max label id rather than a percentile stretch. |

#### `TestExportFilteredCSV`
| Test | What it checks |
|---|---|
| `test_writes_only_included_rows` | Only rows whose label maps to `include=True` are written. |
| `test_missing_flag_defaults_to_included` | A label absent from the flag dict is treated as included. |
| `test_output_name_follows_explore_pattern` | The output filename is `<stem>_filtered.csv` beside the source CSV. |
| `test_second_export_increments_suffix` | A second export appends a `-1` suffix. |

#### `TestResolveStreamlit`
| Test | What it checks |
|---|---|
| `test_explicit_path_that_exists` | An explicit, existing streamlit path is returned unchanged. |
| `test_explicit_path_missing_raises` | An explicit, non-existent path raises `StreamlitNotFoundError`. |
| `test_falls_back_to_path_lookup` | With no explicit path, resolution falls back to `shutil.which('streamlit')`. |
| `test_not_on_path_raises` | `streamlit` not found on `PATH` raises `StreamlitNotFoundError`. |
| `test_app_path_points_at_packaged_entrypoint` | `_app_path()` points at the packaged `app/explore.py` and it exists. |

#### `TestResolvePort`
| Test | What it checks |
|---|---|
| `test_zero_passes_through_without_probe` | Port `0` is returned unchanged (OS-resolved). |
| `test_in_use_port_falls_back_to_zero` | A port with a live listener falls back to `0`. |
| `test_free_port_passes_through` | A free port is returned unchanged. |

</details>
<br>

### `integration/analyse_integration_test.py`
Integration tests for `evaluator.commands.analyse.analyse.analyse`. A module-scoped `analyse_csv` fixture runs the pipeline once and shares the output path.

<details>
<summary>Test Descriptions</summary>

#### `TestAnalyseOutputFile`

| Test | What it checks |
|---|---|
| `test_csv_file_exists` | A CSV file is written to disk. |
| `test_csv_is_readable` | The file is parseable as a CSV. |
| `test_output_directory_structure` | The CSV is written under `evaluator/analyse/`. |

#### `TestAnalysePerTomogramOutput`
| Test | What it checks |
|---|---|
| `test_per_tomogram_file_matches_collated_rows` | A per-tomogram results file holds the same rows as the collated file. |
| `test_each_results_file_has_its_own_params_sidecar` | Each per-tomogram file has its own parameters sidecar. |
| `test_load_results_reads_the_directory_without_the_collated_file` | `load_results` reads the per-tomogram files when the collated file is absent. |
| `test_no_collation_skips_the_combined_file` | With collation off, no collated file is written. |
| `test_collation_follows_the_configured_default` | Collation follows the configured default when no flag is given. |

#### `TestAnalyseCSVSchema`

| Test | What it checks |
|---|---|
| `test_all_expected_columns_present` | All 14 expected column names are present. |
| `test_no_unexpected_extra_columns` | No additional columns have been accidentally added or renamed. |

#### `TestAnalyseEVDetection`

| Test | What it checks |
|---|---|
| `test_n_rows_equals_n_evs` | All 4 synthetic EVs appear in the output (none incorrectly filtered). |
| `test_all_evs_classified_as_enclosed` | All 4 perfect spherical shells are `is_enclosed=True`. |
| `test_closure_fill_ratio_above_threshold` | All fill ratios exceed the default threshold (0.05). |

#### `TestAnalyseMeasurements`

| Test | What it checks |
|---|---|
| `test_equiv_diameter_within_generator_range` | `equiv_diameter_nm` lies within the default filter range (20–500 nm). |
| `test_major_axis_geq_minor_axis` | `major_axis_diameter >= minor_axis_diameter` for all rows. |
| `test_all_positive_morphology_columns` | Volume and diameter columns are all strictly positive. |
| `test_lumen_volume_positive_for_all_enclosed` | All enclosed EVs have `lumen_volume > 0`. |
| `test_voxel_size_correct` | `voxel_size_nm` matches the generator value (0.536 nm) within 0.1%. |
| `test_measurement_units_are_nm` | `measurement_units` column is `'nm'` for all rows. |
| `test_aspect_ratio_near_one_for_spheres` | Aspect ratios lie in [0.5, 2.0] for near-spherical EVs. |
| `test_qc_metric_columns_finite` | `sphere_rmse_rel`, `solidity`, `arc_coverage`, and `bbox_extent` are all finite. |
| `test_synthetic_spheres_are_vesicle_like` | The clean synthetic shells all pass the (permissive default) QC gate: `is_vesicle_like=True` and empty `qc_flags`. |

#### `TestAnalyseFiltering`

| Test | What it checks |
|---|---|
| `test_high_fill_threshold_excludes_all_evs` | `fill_threshold=1.0` results in `is_enclosed=False` for all rows (if any are written). |
| `test_strict_threshold_flags_debris` | An unreachable `qc_min_solidity=1.0` override flags every component (`is_vesicle_like=False`, `qc_flags` containing `solidity`). |

#### `TestAnalyseInputTypes`

| Test | What it checks |
|---|---|
| `test_binary_segmentation_input_accepted` | `analyse` accepts a binary mask directly and detects all 4 EVs. |
| `test_directory_input_processes_single_file` | Batch mode with a single-file directory produces the same results as single-file mode. |
| `test_no_voxel_size_uses_vox_units` | An MRC without a voxel size header produces `measurement_units='vox'` and `voxel_size_nm=NaN`. |

</details>
<br>

### `integration/config_integration_test.py`
Integration tests confirming pipeline commands correctly resolve, autocreate, and route through the config system end-to-end. Each pipeline command's internal processing function is patched out so the tests exercise only config/output-routing behaviour without needing real MRC content.

<details>
<summary>Test Descriptions</summary>

#### `TestPipelineCommandIntegration`
| Test | What it checks |
|---|---|
| `test_label_autocreates_config_on_first_run` | Running `label_components` against a fresh project directory autocreates `evaluator/config.toml`. |
| `test_label_writes_to_correct_output_dir` | `label_components` creates the `evaluator/label/` output directory. |
| `test_label_params_toml_written` | `label_components` writes an `evaluator/label/params.toml` provenance file. |
| `test_cli_override_reflected_in_params_toml` | A `fill_threshold` override passed to `analyse` is reflected in the written `params.toml`. |
| `test_config_file_unchanged_after_cli_override` | A CLI-level override (`minimum_diameter_nm`) does not mutate `config.toml` on disk. |
| `test_explicit_output_flag_respected` | Passing an explicit output directory routes both the config file and results under that directory. |
| `test_reuses_existing_config_on_second_run` | A second run does not overwrite a manually edited `config.toml`. |
| `test_no_editor_opens_during_pipeline_run` | Pipeline commands never call `click.edit`, regardless of context. |

</details>
<br>

### `integration/label_integration_test.py`
Integration tests for `label_components` against the full 300 x 682 x 960 synthetic segmentation.

<details>
<summary>Test Descriptions</summary>

#### `TestLabelComponentsOutput`
| Test | What it checks |
|---|---|
| `test_output_file_created` | Exactly one MRC file is written to the output directory. |
| `test_output_directory_created` | `evaluator/label/` is created. |
| `test_output_filename_contains_stem` | The output filename contains the input file's stem. |
| `test_output_shape_matches_input` | Output volume shape equals input volume shape. |
| `test_output_voxel_size_preserved` | Output MRC header voxel size matches input within 0.1%. |

#### `TestLabelComponentsLabels`
| Test | What it checks |
|---|---|
| `test_output_has_more_than_two_unique_values` | Output contains background + ≥1 labelled components. |
| `test_n_components_matches_generator` | Exactly 4 components are labelled (matching seed=42, N_EVS=4). |
| `test_background_is_zero` | Background voxels are labelled 0. |
| `test_reliability_table_has_one_row_per_label` | The reliability CSV has one row per label in the output MRC, and every tier is `ok`, `borderline` or `weak`. |

#### `TestLabelComponentsNamingConflict`
| Test | What it checks |
|---|---|
| `test_second_run_appends_numeric_suffix` | Running label twice in the same output directory produces two files, the second with a `-1` suffix. |

#### `TestLabelComponentsFilterOverrides`
| Test | What it checks |
|---|---|
| `test_high_min_arc_coverage_excludes_all` | An unreachable `min_arc_coverage=1.01` override excludes all components (max label = 0). |
| `test_tight_diameter_range_excludes_all` | A diameter filter range far outside the synthetic EV sizes excludes all components. |
| `test_default_thresholds_retain_all_evs` | With default filter thresholds, all 4 synthetic EVs are retained. |

</details>
<br>

### `integration/model_integration_test.py`
Integration tests for `evaluator.commands.model.model.model_evs`.

<details>
<summary>Test Descriptions</summary>

#### `TestModelOutputFiles`

| Test | What it checks |
|---|---|
| `test_results_json_exists` | `evaluator/model/model_results.json` is written. |
| `test_fitted_mrc_exists` | `evaluator/model/model_fitted.mrc` is written. |
| `test_params_toml_exists` | `evaluator/model/params.toml` is written. |
| `test_params_toml_readable` | `params.toml` parses as TOML and contains `rmse_relative_max` and `min_points`. |

#### `TestModelResultsSchema`

| Test | What it checks |
|---|---|
| `test_payload_has_parameters_and_results` | The results JSON has top-level `parameters` and `results` keys. |
| `test_n_results_equals_n_evs` | `results` contains exactly 4 records (one per synthetic EV). |
| `test_all_expected_keys_present` | Every record contains all expected keys (`chosen_model`, `centre`, `radius`, `radii`, `orientation`, `rmse_nm`, `bic_sphere`, `bic_ellipsoid`, `reliability`, `beam_axis`, `sphere_fit`, `ellipsoid_fit`, `source_file`, `label_id`). |
| `test_provenance_records_n_vesicles` | `parameters['n_vesicles_fitted']` equals 4. |

#### `TestModelFitQuality`

| Test | What it checks |
|---|---|
| `test_all_reliable_for_clean_synthetic_spheres` | Every synthetic EV record passes the reliability gate (`is_reliable=True`). |
| `test_radius_within_plausible_bounds` | Each fitted radius (nm) falls within the plausible bounds implied by the generator's inner/outer radius range. |
| `test_chosen_model_is_recognised` | `chosen_model` is one of the recognised model labels (`sphere`, `ellipsoid`, `sphere (anisotropy)`, `sphere (beam-axis)`, `sphere (degenerate)`). |

#### `TestModelFittedMRC`

| Test | What it checks |
|---|---|
| `test_fitted_mrc_readable` | `model_fitted.mrc` is readable via `readMRCFile`. |
| `test_fitted_mrc_has_labels` | The set of non-zero label values in the fitted MRC matches the set of `label_id`s in the results. |

#### `TestModelCollation`
| Test | What it checks |
|---|---|
| `test_batch_writes_collated_file_with_every_record` | The collated model file holds every record from the batch. |
| `test_no_collation_skips_the_combined_file` | With collation off, no collated model file is written. |
| `test_csv_format_writes_params_sidecar_per_file` | CSV model output writes a params sidecar per file. |

#### `TestModelConfigOverrides`

| Test | What it checks |
|---|---|
| `test_overrides_recorded_in_params_toml` | `rmse_relative_max`/`min_points` overrides are captured in `params.toml`. |
| `test_strict_min_points_override_fails_reliability` | An unreachably high `min_points` override flips every EV to `is_reliable=False`/`count_ok=False`, confirming the override reaches the reliability check itself rather than only being recorded in provenance. |

</details>
<br>

### `integration/plot_integration_test.py`
Integration tests for `evaluator.commands.plot.plot.run_plot`. **This is skipped when `Rscript` is not found on `PATH`.**

<details>
<summary>Test Descriptions</summary>

#### `TestPlotDistributionsQC`

| Test | What it checks |
|---|---|
| `test_distributions_summary_stats_written` | `distributions/summary_stats.xlsx` is written and contains more than a header row. |
| `test_qc_summary_written` | `qc/qc_summary.xlsx` is written, with the tomogram name in the first data row. |
| `test_density_svg_written_per_feature` | A per-feature density plot SVG (e.g. `equiv_diameter_nm_density.svg`) is written. |
| `test_index_md_lists_both_sections` | `index.md` lists both the `distributions/` and `qc/` section directories. |

#### `TestPlotConcordance`

| Test | What it checks |
|---|---|
| `test_concordance_requires_matching_rows` | A model JSON whose `source_file`/`label_id` do not match any analyse row produces no `concordance_stats.xlsx` (no matching rows to compare). |

</details>
<br>

### `cli/cli_test.py`
CLI tests using `typer.testing.CliRunner`.

<details>
<summary>Test Descriptions</summary>

#### `TestRootCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator --help` exits 0. |
| `test_no_args_exits_zero` | Invoking with no arguments prints help and exits 0. |
| `test_invalid_flag_exits_nonzero` | An unrecognised flag exits non-zero. |

#### `TestLabelCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator label --help` exits 0. |
| `test_missing_argument_exits_nonzero` | Missing `SEGMENTATION` argument exits non-zero. |
| `test_nonexistent_file_exits_nonzero` | A path that does not exist exits non-zero. |
| `test_valid_small_mrc_exits_zero` | A tiny valid MRC is processed and exits 0. |

#### `TestModelCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator model --help` exits 0. |
| `test_missing_argument_exits_nonzero` | Missing input argument exits non-zero. |
| `test_nonexistent_file_exits_nonzero` | A path that does not exist exits non-zero. |
| `test_valid_labelled_mrc_exits_zero` | Running against the cached labelled MRC exits 0. |
| `test_output_files_created` | `model_fitted.mrc` and `params.toml` are written to the output directory. |

#### `TestAnalyseCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator analyse --help` exits 0. |
| `test_missing_argument_exits_nonzero` | Missing `INPUT` argument exits non-zero. |
| `test_negative_min_diam_exits_nonzero` | `--min-diam -1` (below 0 minimum) exits non-zero. |
| `test_fill_threshold_above_one_exits_nonzero` | `--fill-threshold 1.5` (above 1.0 maximum) exits non-zero. |
| `test_qc_aspect_ratio_below_one_exits_nonzero` | `--qc-max-aspect-ratio 0.5` (below the 1.0 minimum) exits non-zero. |
| `test_qc_max_fit_points_below_min_exits_nonzero` | `--qc-max-fit-points 2` (below the minimum point count) exits non-zero. |
| `test_qc_override_reflected_in_params_toml` | `--qc-max-aspect-ratio`/`--qc-max-fit-points` overrides run successfully and are captured in the written `params.toml`. |

#### `TestPlotCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator plot --help` exits 0. |
| `test_no_input_exits_nonzero` | Invoking with neither `--analyse` nor `--model` exits non-zero. |
| `test_nonexistent_analyse_file_exits_nonzero` | A non-existent `--analyse` path exits non-zero. |
| `test_nonexistent_model_file_exits_nonzero` | A non-existent `--model` path exits non-zero. |
| `test_valid_analyse_only_dispatches` | A valid `--analyse` CSV with `--section qc` exits 0 (Rscript resolution/dispatch mocked out). |

#### `TestVisualiseCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator visualise --help` exits 0. |
| `test_movie_missing_argument_exits_nonzero` | Missing `INPUT` argument for `movie` exits non-zero. |
| `test_overlay_missing_csv_exits_nonzero` | Omitting `--csv` for `overlay` exits non-zero. |
| `test_isoview_valid_mrc_exits_zero` | A tiny valid MRC is processed by `isoview` and exits 0. |

#### `TestConfigCLI`

| Test | What it checks |
|---|---|
| `test_creates_config_in_fresh_directory` | `evaluator config <dir>` creates `evaluator/config.toml` in a fresh directory and exits 0. |
| `test_creation_message_shown` | The CLI output contains "Created" on first-time creation. |
| `test_offer_to_edit_yes_opens_editor` | Confirming "edit now?" opens the editor (`click.edit` called once). |
| `test_offer_to_edit_no_skips_editor` | Declining "edit now?" skips the editor. |
| `test_interactive_flag_passed_through_on_create` | `-i` on a fresh directory drives stepwise prompting through to a 0/2 exit. |
| `test_existing_config_edits_immediately` | Pointing at a directory with an existing config opens the editor immediately, without the "Edit it now?" prompt. |
| `test_existing_config_interactive` | `-i` against an existing config drives stepwise prompting. |
| `test_pointed_directly_at_file` | Pointing directly at a `.toml` file opens the editor for that exact file. |

#### `TestExploreCLI`

| Test | What it checks |
|---|---|
| `test_help_exits_zero` | `evaluator explore --help` exits 0. |
| `test_nonexistent_root_exits_nonzero` | A non-existent root argument exits non-zero. |
| `test_root_must_be_a_directory` | A file passed as the root argument exits non-zero. |
| `test_defaults_to_cwd_and_dispatches` | With no argument, the command resolves the streamlit binary and dispatches (Streamlit launch mocked). |
| `test_explicit_root_passed_through_to_dispatch` | An explicit root directory reaches `dispatch(root_dir=...)`. |
| `test_port_option_forwarded` | `--port` is passed to `resolve_port` and the resolved port reaches `dispatch(port=...)`. |

</details>
<br>

<br>

---
<p align="right"><a href="#evaluator---test-suite">^ Back to top</a></p>
