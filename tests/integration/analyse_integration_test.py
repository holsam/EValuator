# -- Import external dependencies ------
import mrcfile, pytest
import numpy as np
import pandas as pd
from pathlib import Path

# -- Import internal dependencies ------
from evaluator.commands.analyse.analyse import analyse
from evaluator.utils import config as confutil
from evaluator.utils import results as resultsutil

# -- Define constants ------------------
N_EVS = 4
VOX_NM = 0.536
EXPECTED_COLUMNS = [
    "tomogram", "label", "equiv_diameter_nm",
    "major_axis_diameter", "minor_axis_diameter",
    "xy_diameter_nm", "aspect_ratio", "eccentricity",
    "membrane_volume", "lumen_volume", "surface_area",
    "is_enclosed", "closure_fill_ratio",
    "sphere_rmse_rel", "solidity", "arc_coverage", "bbox_extent",
    "is_vesicle_like", "touches_z_boundary", "qc_flags",
    "membrane_thickness_nm", "membrane_thickness_source",
    "voxel_size_nm", "measurement_units",
    "centroid_z_vox", "centroid_y_vox", "centroid_x_vox",
]

# -- Define module fixture -------------
@pytest.fixture(scope="module")
def analyse_csv(labelled_path, tmp_path_factory):
    """
    Run analyse once on the cached labelled MRC with csv output and return the
    path to the collated CSV. The pipeline is run with default diameter filter values.
    """
    out = tmp_path_factory.mktemp("analyse_output")
    config_path = out / "evaluator" / "config.toml"
    confutil.create_default_config(config_path)
    config_path.write_text(config_path.read_text().replace('format = "json"', 'format = "csv"'))
    analyse(labelled_path, out)
    csv_dir = out / "evaluator" / "analyse"
    assert len(list(csv_dir.glob("*_analyse_results.csv"))) == 1, (
        "analyse did not produce exactly one per-tomogram CSV. "
        "Check that labelled_path contains labelled components within the diameter filter."
    )
    return csv_dir / "analyse_results_all.csv"

# -- Define output file test -----------
class TestAnalyseOutputFile:
    def test_csv_file_exists(self, analyse_csv):
        assert analyse_csv.exists()
    def test_csv_is_readable(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert isinstance(df, pd.DataFrame)
    def test_output_directory_structure(self, analyse_csv):
        assert "evaluator/analyse" in str(analyse_csv)

# -- Define CSV schema test ------------
# -- Define per-tomogram output test ---
class TestAnalysePerTomogramOutput:
    def test_per_tomogram_file_matches_collated_rows(self, analyse_csv):
        (per,) = analyse_csv.parent.glob("*_analyse_results.csv")
        assert len(pd.read_csv(per)) == len(pd.read_csv(analyse_csv))

    def test_each_results_file_has_its_own_params_sidecar(self, analyse_csv):
        (per,) = analyse_csv.parent.glob("*_analyse_results.csv")
        assert (per.parent / f"{per.stem}.params.toml").exists()

    def test_load_results_reads_the_directory_without_the_collated_file(self, analyse_csv):
        df = resultsutil.load_results(analyse_csv.parent, "analyse")
        assert len(df) == len(pd.read_csv(analyse_csv)) and "stem" in df.columns

    def test_no_collation_skips_the_combined_file(self, labelled_path, tmp_path):
        analyse(labelled_path, tmp_path, collate=False)
        out = tmp_path / "evaluator" / "analyse"
        assert list(out.glob("*_analyse_results.*")) and not list(out.glob("analyse_results_all.*"))

    def test_collation_follows_the_configured_default(self, labelled_path, tmp_path):
        analyse(labelled_path, tmp_path)
        assert (tmp_path / "evaluator" / "analyse" / "analyse_results_all.csv").exists()

# -- Define analyse schema test ---
class TestAnalyseCSVSchema:
    def test_all_expected_columns_present(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
        assert not missing, f"Missing CSV columns: {missing}"
    def test_no_unexpected_extra_columns(self, analyse_csv):
        """Guard against accidental column additions or renames."""
        df = pd.read_csv(analyse_csv)
        extra = [c for c in df.columns if c not in EXPECTED_COLUMNS]
        assert not extra, f"Unexpected CSV columns: {extra}"

# -- Define row counts and EV detection class
class TestAnalyseEVDetection:
    def test_n_rows_equals_n_evs(self, analyse_csv):
        """All four synthetic EVs must pass the default diameter filter."""
        df = pd.read_csv(analyse_csv)
        assert len(df) == N_EVS, (
            f"Expected {N_EVS} EVs in output, found {len(df)}. "
            "One or more synthetic EVs may have been incorrectly filtered."
        )
    def test_all_evs_classified_as_enclosed(self, analyse_csv):
        """Synthetic perfect spherical shells must all be enclosed."""
        df = pd.read_csv(analyse_csv)
        assert df["is_enclosed"].all(), (
            "One or more synthetic EVs were not classified as enclosed. "
            "Check morphologicalClosure and checkEnclosed logic."
        )
    def test_closure_fill_ratio_above_threshold(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert (df["closure_fill_ratio"] > 0.05).all()

# -- Define measurement values test ----
class TestAnalyseMeasurements:
    def test_equiv_diameter_within_generator_range(self, analyse_csv):
        """
        Synthetic EVs have outer diameters 42.9-128.6 nm (r_outer 40-120 vox).
        equiv_diameter is derived from shell volume inversion using the default membrane thickness of 7nm (which differs slightly from true shell thickness of 5.4nm).
        """
        df = pd.read_csv(analyse_csv)
        assert (df["equiv_diameter_nm"] > 35.0).all()
        assert (df["equiv_diameter_nm"] < 150.0).all()
    def test_membrane_thickness_columns(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert (df["membrane_thickness_source"] == "estimated").all()
        assert (df["membrane_thickness_nm"] > 0).all()
    def test_major_axis_geq_minor_axis(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert (df["major_axis_diameter"] >= df["minor_axis_diameter"]).all()
    def test_all_positive_morphology_columns(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        for col in ["equiv_diameter_nm", "membrane_volume", "major_axis_diameter", "minor_axis_diameter"]:
            assert (df[col] > 0).all(), f"Non-positive value found in column '{col}'"
    def test_lumen_volume_positive_for_all_enclosed(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        enclosed = df[df["is_enclosed"]]
        assert (enclosed["lumen_volume"] > 0).all()
    def test_voxel_size_correct(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert np.allclose(df["voxel_size_nm"], VOX_NM, rtol=1e-3)
    def test_measurement_units_are_nm(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        assert (df["measurement_units"] == "nm").all()
    def test_aspect_ratio_near_one_for_spheres(self, analyse_csv):
        """Synthetic perfect spheres must have aspect ratios close to 1.0."""
        df = pd.read_csv(analyse_csv)
        assert (df["aspect_ratio"] > 0.98).all()
        assert (df["aspect_ratio"] < 1.02).all()
    def test_qc_metric_columns_finite(self, analyse_csv):
        df = pd.read_csv(analyse_csv)
        for col in ["sphere_rmse_rel", "solidity", "arc_coverage", "bbox_extent"]:
            assert np.isfinite(df[col]).all(), f"Non-finite value in '{col}'"
    def test_synthetic_spheres_are_vesicle_like(self, analyse_csv):
        """The synthetic perfect shells must all pass the (permissive) QC gate."""
        df = pd.read_csv(analyse_csv)
        assert df["is_vesicle_like"].all()
        assert (df["qc_flags"].fillna("") == "").all()
    def test_strict_threshold_flags_debris(self, labelled_path, tmp_path):
        """An impossibly strict solidity bound (>1, unreachable) flags every component."""
        analyse(labelled_path, tmp_path, qc_min_solidity=1.0)
        csvs = list((tmp_path / "evaluator" / "analyse").glob("*.csv"))
        df = pd.read_csv(csvs[0])
        assert not df["is_vesicle_like"].any()
        assert df["qc_flags"].str.contains("solidity").all()

# -- Define filtering behaviour test ---
class TestAnalyseFiltering:
    def test_high_fill_threshold_excludes_all_evs(self, labelled_path, tmp_path):
        """
        A fill threshold of 1.0 (nothing can satisfy fill_ratio > 1.0) should classify all EVs as non-enclosed
        """
        analyse(labelled_path, tmp_path, fill_threshold=1.0)
        csv_dir = tmp_path / "evaluator" / "analyse"
        csvs = list(csv_dir.glob("*.csv"))
        if csvs:
            df = pd.read_csv(csvs[0])
            assert not df["is_enclosed"].any()

# -- Define input type test ------------
class TestAnalyseInputTypes:
    def test_binary_segmentation_input_accepted(self, seg_path, tmp_path):
        """
        analyse must accept a binary segmentation mask directly and
        produce the same number of EVs as with a pre-labelled input.
        """
        analyse(seg_path, tmp_path)
        csv_dir = tmp_path / "evaluator" / "analyse"
        csvs = list(csv_dir.glob("*_analyse_results.csv"))
        assert len(csvs) == 1
        df = pd.read_csv(csvs[0])
        assert len(df) == N_EVS

    def test_fitted_mrc_input_skipped_not_measured(self, tmp_path):
        from evaluator.utils.mrc import FITTED_MRC_LABEL, writeMRCFile
        fitted = np.zeros((10, 10, 10), dtype=np.uint16)
        fitted[2:8, 2:8, 2:8] = 1
        fitted_path = tmp_path / "fitted.mrc"
        writeMRCFile(fitted, 1.0, fitted_path, label=FITTED_MRC_LABEL)
        analyse(fitted_path, tmp_path)
        csv_dir = tmp_path / "evaluator" / "analyse"
        assert not csv_dir.exists() or list(csv_dir.glob("*.csv")) == []

    def test_directory_input_processes_single_file(self, labelled_path, tmp_path_factory):
        """
        Passing a directory containing one labelled MRC must produce a CSV
        with the same results as passing the file directly.
        """
        import shutil
        tmp_in = tmp_path_factory.mktemp("dir_input")
        tmp_out = tmp_path_factory.mktemp("dir_output")
        shutil.copy(labelled_path, tmp_in / labelled_path.name)
        analyse(tmp_in, tmp_out)
        csv_dir = tmp_out / "evaluator" / "analyse"
        csvs = list(csv_dir.glob("*_analyse_results.csv"))
        assert len(csvs) == 1
        df = pd.read_csv(csvs[0])
        assert len(df) == N_EVS

    def test_no_voxel_size_uses_vox_units(self, tmp_path):
        """
        An MRC with no voxel size header must produce output with
        measurement_units='vox' and voxel_size_nm=None.
        """
        # Build a small binary MRC with no voxel size
        seg = np.zeros((30, 30, 30), dtype=np.float32)
        zz, yy, xx = np.indices((30, 30, 30))
        dist = np.sqrt((zz - 15) ** 2 + (yy - 15) ** 2 + (xx - 15) ** 2)
        seg[(dist >= 5) & (dist <= 10)] = 1.0
        mrc_path = tmp_path / "no_vox.mrc"
        with mrcfile.new(str(mrc_path)) as mrc:
            mrc.set_data(seg)
            # Deliberately leave voxel_size at 0.0 (default)
        out = tmp_path / "out"
        analyse(mrc_path, out)
        csv_dir = out / "evaluator" / "analyse"
        csvs = list(csv_dir.glob("*.csv"))
        # Component is within the volume; no size filter applied (no voxel size)
        if csvs:
            df = pd.read_csv(csvs[0])
            assert (df["measurement_units"] == "vox").all()
            assert df["voxel_size_nm"].isna().all()