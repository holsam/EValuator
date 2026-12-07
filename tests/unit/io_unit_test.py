'''
Unit tests for `evaluator.utils.io`
'''

# ====================
# Import internal dependencies
# ====================
from evaluator.utils import io as ioutil

# ====================
# Define tests
# ====================
RECORDS = [{'label_id': 1, 'radius': 10.0}]

class TestWriteResults:
    def test_dotted_stem_is_kept_json(self, tmp_path):
        result = ioutil.write_results(RECORDS, {'a': 1}, tmp_path / 'x_Vol.denoised_labelled_model_results', 'json')
        assert result.primary_path.name == 'x_Vol.denoised_labelled_model_results.json'

    def test_dotted_stem_is_kept_csv(self, tmp_path):
        result = ioutil.write_results(RECORDS, {'a': 1}, tmp_path / 'x_Vol.denoised_labelled_model_results', 'csv')
        assert result.primary_path.name == 'x_Vol.denoised_labelled_model_results.csv'
        assert result.params_path.name == 'x_Vol.denoised_labelled_model_results.params.toml'

    def test_two_csv_files_keep_separate_params(self, tmp_path):
        ioutil.write_results(RECORDS, {'tomogram': 'a'}, tmp_path / 'a_results', 'csv')
        ioutil.write_results(RECORDS, {'tomogram': 'b'}, tmp_path / 'b_results', 'csv')
        assert ioutil.read_results(tmp_path / 'a_results.csv')[1] == {'tomogram': 'a'}
        assert ioutil.read_results(tmp_path / 'b_results.csv')[1] == {'tomogram': 'b'}

    def test_none_parameters_are_dropped_for_csv(self, tmp_path):
        params = {'config': {'max_workers': None, 'rmse': 0.15}, 'n': 1}
        ioutil.write_results(RECORDS, params, tmp_path / 'r', 'csv')
        assert ioutil.read_results(tmp_path / 'r.csv')[1] == {'config': {'rmse': 0.15}, 'n': 1}

    def test_json_round_trip(self, tmp_path):
        result = ioutil.write_results(RECORDS, {'a': 1}, tmp_path / 'r', 'json')
        assert ioutil.read_results(result.primary_path) == (RECORDS, {'a': 1})

    def test_legacy_shared_params_sidecar_still_read(self, tmp_path):
        (tmp_path / 'old.csv').write_text('label_id,radius\n1,10.0\n')
        (tmp_path / 'params.toml').write_text('a = 1\n')
        assert ioutil.read_results(tmp_path / 'old.csv')[1] == {'a': 1}
