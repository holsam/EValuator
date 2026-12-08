# ====================
# Import external dependencies
# ====================
import json, numpy as np, pytest, tomllib

# ====================
# Import internal dependencies
# ====================
from evaluator.commands.model.model import model_batch, model_evs
from evaluator.utils import config as confutil
from evaluator.utils.mrc import readMRCFile, writeMRCFile

# ====================
# Define constants
# ====================
N_EVS = 4
VOX_NM = 0.536
R_OUTER_MIN, R_OUTER_MAX = 40, 120
SHELL_THICKNESS_VOX = 10
EXPECTED_RECORD_KEYS = {
    'chosen_model', 'centre', 'radius', 'radii', 'orientation',
    'rmse_nm', 'bic_sphere', 'bic_ellipsoid', 'reliability',
    'beam_axis', 'sphere_fit', 'ellipsoid_fit',
    'source_file', 'label_id',
}
# Loose bound: fits average across the shell thickness, so the fitted
# radius should sit somewhere between the inner and outer generator bounds.
MIN_PLAUSIBLE_RADIUS_NM = (R_OUTER_MIN - SHELL_THICKNESS_VOX) * VOX_NM
MAX_PLAUSIBLE_RADIUS_NM = R_OUTER_MAX * VOX_NM

# ====================
# Define module functions/fixtures
# ====================
# _pin_json: write a config pinning json output, since the shipped default format is csv
def _pin_json(out: Path) -> None:
    config_path = out / 'evaluator' / 'config.toml'
    confutil.create_default_config(config_path)
    config_path.write_text(config_path.read_text().replace('format = "csv"', 'format = "json"'))

def _results_json(model_dir, input_path):
    return model_dir / f'{input_path.stem}_model_results.json'

def _fitted_mrc(model_dir, input_path):
    return model_dir / f'{input_path.stem}_model_fitted.mrc'

@pytest.fixture(scope='module')
def model_output(labelled_path, tmp_path_factory):
    '''Run model once on the cached labelled MRC and return the output directory.'''
    out = tmp_path_factory.mktemp('model_output')
    _pin_json(out)
    model_evs(labelled_path, out)
    model_dir = out / 'evaluator' / 'model'
    assert model_dir.exists(), (
        'model_evs did not produce the expected output directory. '
        'Check that model_evs writes to <out_dir>/evaluator/model/.'
    )
    return model_dir

@pytest.fixture(scope='module')
def model_results(model_output):
    '''Load the results JSON produced by model_evs.'''
    results_path = model_output / 'test_segmentation_labelled_model_results.json'
    assert results_path.exists()
    payload = json.loads(results_path.read_text())
    return payload

# ====================
# Define output file tests
# ====================
class TestModelOutputFiles:
    def test_results_json_exists(self, model_output):
        assert (model_output / 'test_segmentation_labelled_model_results.json').exists()

    def test_fitted_mrc_exists(self, model_output):
        assert (model_output / 'test_segmentation_labelled_model_fitted.mrc').exists()

    def test_params_toml_exists(self, model_output):
        assert (model_output / 'params.toml').exists()

    def test_params_toml_readable(self, model_output):
        data = tomllib.loads((model_output / 'params.toml').read_text())
        assert 'rmse_relative_max' in data
        assert 'min_points' in data


# ====================
# Define results schema tests
# ====================
class TestModelResultsSchema:
    def test_payload_has_parameters_and_results(self, model_results):
        assert 'parameters' in model_results
        assert 'results' in model_results

    def test_n_results_equals_n_evs(self, model_results):
        assert len(model_results['results']) == N_EVS

    def test_all_expected_keys_present(self, model_results):
        for record in model_results['results']:
            missing = EXPECTED_RECORD_KEYS - record.keys()
            assert not missing, f'Missing keys in record: {missing}'

    def test_provenance_records_n_vesicles(self, model_results):
        assert model_results['parameters']['n_vesicles_fitted'] == N_EVS


# ====================
# Define fit quality tests
# ====================
class TestModelFitQuality:
    def test_all_reliable_for_clean_synthetic_spheres(self, model_results):
        '''Clean, well-sampled spherical shells should all pass the reliability gate.'''
        for record in model_results['results']:
            assert record['reliability']['is_reliable'] is True, (
                f'Label {record['label_id']} was not classified as reliable: '
                f'{record['reliability']}'
            )
    def test_radius_within_plausible_bounds(self, model_results):
        for record in model_results['results']:
            assert MIN_PLAUSIBLE_RADIUS_NM < record['radius'] < MAX_PLAUSIBLE_RADIUS_NM, (
                f'Label {record['label_id']} radius {record['radius']:.2f} nm '
                f'outside plausible bounds'
            )
    def test_chosen_model_is_recognised(self, model_results):
        valid = {
            'sphere', 'ellipsoid', 'sphere (anisotropy)',
            'sphere (beam-axis)', 'sphere (degenerate)',
        }
        for record in model_results['results']:
            assert record['chosen_model'] in valid

# ====================
# Define fitted MRC tests
# ====================
class TestModelFittedMRC:
    def test_fitted_mrc_readable(self, model_output):
        data, _ = readMRCFile(model_output / 'test_segmentation_labelled_model_fitted.mrc')
        assert data is not None
    def test_fitted_mrc_has_labels(self, model_output, model_results):
        '''All four synthetic EVs are reliable, so all four should be rasterised.'''
        data, _ = readMRCFile(model_output / 'test_segmentation_labelled_model_fitted.mrc')
        labels = set(int(v) for v in set(data.flatten().tolist()) if v != 0)
        expected = {record['label_id'] for record in model_results['results']}
        assert labels == expected

# ====================
# Define config override tests
# ====================
class TestModelConfigOverrides:
    def test_overrides_recorded_in_params_toml(self, labelled_path, tmp_path):
        '''Overrides must be captured in provenance/params.toml.'''
        _pin_json(tmp_path)
        model_evs(labelled_path, tmp_path, rmse_relative_max=0.5, min_points=5)
        params_path = tmp_path / 'evaluator' / 'model' / 'params.toml'
        data = tomllib.loads(params_path.read_text())
        assert data['rmse_relative_max'] == 0.5
        assert data['min_points'] == 5

    def test_binary_mask_input_warns(self, tmp_path, monkeypatch):
        import evaluator.commands.model.model as model_cmd
        binary = np.zeros((20, 20, 20), dtype=np.float32)
        binary[5:15, 5:15, 5:15] = 1.0
        mask_path = tmp_path / "binary_mask.mrc"
        writeMRCFile(binary, 1.0, mask_path)
        warnings = []
        monkeypatch.setattr(model_cmd.lg, "warning", lambda msg: warnings.append(msg))
        model_evs(mask_path, tmp_path)
        assert any("only one non-zero label found" in w for w in warnings)

    def test_strict_min_points_override_fails_reliability(self, labelled_path, tmp_path):
        '''
        A deliberately unreachable min_points threshold must flip every synthetic EV to unreliable, confirming the override reaches _assess_reliability rather than only being recorded in provenance.
        '''
        _pin_json(tmp_path)
        model_evs(labelled_path, tmp_path, min_points=10_000_000)
        results_path = tmp_path / 'evaluator' / 'model' / 'test_segmentation_labelled_model_results.json'
        payload = json.loads(results_path.read_text())
        for record in payload['results']:
            assert record['reliability']['is_reliable'] is False
            assert record['reliability']['count_ok'] is False
# ====================
# Define collation tests
# ====================
class TestModelCollation:
    def test_batch_writes_collated_file_with_every_record(self, labelled_path, tmp_path):
        _pin_json(tmp_path)
        model_batch(labelled_path, tmp_path)
        model_dir = tmp_path / 'evaluator' / 'model'
        (per_tomo,) = model_dir.glob('*_model_results.json')
        collated = json.loads((model_dir / 'model_results_all.json').read_text())
        assert collated['results'] == json.loads(per_tomo.read_text())['results']

    def test_no_collation_skips_the_combined_file(self, labelled_path, tmp_path):
        _pin_json(tmp_path)
        model_batch(labelled_path, tmp_path, collate=False)
        model_dir = tmp_path / 'evaluator' / 'model'
        assert list(model_dir.glob('*_model_results.json')) and not list(model_dir.glob('model_results_all.*'))

    def test_csv_format_writes_params_sidecar_per_file(self, labelled_path, tmp_path):
        config_path = tmp_path / 'evaluator' / 'config.toml'
        confutil.create_default_config(config_path)
        config_path.write_text(config_path.read_text().replace('format = "json"', 'format = "csv"'))
        model_batch(labelled_path, tmp_path, max_workers=1)
        model_dir = tmp_path / 'evaluator' / 'model'
        (per_tomo,) = model_dir.glob('*_model_results.csv')
        assert (model_dir / f'{per_tomo.stem}.params.toml').exists()
        assert (model_dir / 'params.toml').exists()
