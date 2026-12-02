'''
Unit tests for `evaluator.utils.results`
'''

# ====================
# Import external dependencies
# ====================
import os, pandas as pd, pytest

# ====================
# Import internal dependencies
# ====================
from evaluator.utils import io as ioutil
from evaluator.utils import results as resultsutil

# ====================
# Define helpers
# ====================
def _analyse_rows(tomogram, labels):
    return [{'tomogram': tomogram, 'label': i, 'equiv_diameter_nm': 50.0 + i, 'is_vesicle_like': i != 2} for i in labels]

def _model_rows(source, labels):
    return [{'source_file': source, 'label_id': i, 'radius': 20.0 + i, 'reliability': {'is_reliable': i != 2}} for i in labels]

def _write_analyse(directory, stem, labels, fmt='json'):
    name = resultsutil.per_tomo_name(stem, 'analyse')
    return ioutil.write_results(_analyse_rows(f'{stem}.mrc', labels), {}, directory / name, fmt).primary_path

def _write_model(directory, stem, labels, fmt='json'):
    name = resultsutil.per_tomo_name(stem, 'model')
    return ioutil.write_results(_model_rows(f'/data/{stem}.mrc', labels), {}, directory / name, fmt).primary_path

# ====================
# Define normalise tests
# ====================
class TestNormalise:
    def test_analyse_gets_stem(self):
        df = resultsutil.normalise(pd.DataFrame({'tomogram': ['t1_labelled.mrc.gz'], 'label': [1]}), 'analyse')
        assert df['stem'].tolist() == ['t1']

    def test_model_gets_label_tomogram_stem_and_diameter(self):
        df = resultsutil.normalise(pd.DataFrame({'source_file': ['/x/t1_labelled.mrc'], 'label_id': [3], 'radius': [10.0]}), 'model')
        row = df.iloc[0]
        assert (row['label'], row['tomogram'], row['stem'], row[resultsutil.SIZE_COL]) == (3, 't1_labelled.mrc', 't1', 20.0)
        assert 'label_id' in df.columns and 'source_file' in df.columns

    def test_missing_key_columns_do_not_raise(self):
        assert list(resultsutil.normalise(pd.DataFrame({'x': [1]}), 'model').columns) == ['x']

# ====================
# Define load_results tests
# ====================
class TestLoadResults:
    def test_directory_concatenates_per_tomogram_files(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1, 2])
        _write_analyse(tmp_path, 'b_labelled', [1])
        df = resultsutil.load_results(tmp_path, 'analyse')
        assert len(df) == 3 and set(df['stem']) == {'a', 'b'}

    def test_stem_filter_reads_only_that_file(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1, 2])
        bad = _write_analyse(tmp_path, 'b_labelled', [1])
        bad.write_text('not json')   # would raise if read
        assert len(resultsutil.load_results(tmp_path, 'analyse', stem='a')) == 2

    def test_model_frame_is_flattened(self, tmp_path):
        _write_model(tmp_path, 'a_labelled', [1, 2])
        df = resultsutil.load_results(tmp_path, 'model')
        assert df['reliability.is_reliable'].tolist() == [True, False]
        assert df['label'].tolist() == [1, 2]

    def test_legacy_combined_csv_keeps_booleans(self, tmp_path):
        (tmp_path / 'evaluator-analyse_results.csv').write_text(
            'tomogram,label,is_vesicle_like\na_labelled.mrc,1,True\nb_labelled.mrc,1,False\n')
        df = resultsutil.load_results(tmp_path, 'analyse')
        assert df['is_vesicle_like'].dtype == bool and set(df['stem']) == {'a', 'b'}

    def test_file_path_read_directly_and_stem_filtered(self, tmp_path):
        path = tmp_path / 'combined.csv'
        path.write_text('tomogram,label\na_labelled.mrc,1\nb_labelled.mrc,1\n')
        assert len(resultsutil.load_results(path, 'analyse', stem='b')) == 1

    def test_per_tomogram_files_win_over_collated_file(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1])
        ioutil.write_results(_analyse_rows('a.mrc', [1, 2, 3]), {}, tmp_path / resultsutil.collated_name('analyse'), 'json')
        assert len(resultsutil.load_results(tmp_path, 'analyse')) == 1

    def test_directory_without_results_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            resultsutil.load_results(tmp_path, 'analyse')

    def test_unknown_stem_gives_empty_frame(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1])
        assert resultsutil.load_results(tmp_path, 'analyse', stem='zzz').empty

# ====================
# Define find_results tests
# ====================
class TestFindResults:
    def test_maps_tomogram_stem_to_file(self, tmp_path):
        path = _write_analyse(tmp_path, 'a.denoised_labelled', [1])
        assert resultsutil.find_results(tmp_path, 'analyse') == {'a': path}

    def test_newest_format_wins_for_one_stem(self, tmp_path):
        old = _write_analyse(tmp_path, 'a_labelled', [1], 'json')
        new = _write_analyse(tmp_path, 'a_labelled', [1], 'csv')
        os.utime(old, (1, 1))
        assert resultsutil.find_results(tmp_path, 'analyse') == {'a': new}

    def test_combined_file_maps_every_stem_to_itself(self, tmp_path):
        path = tmp_path / 'evaluator-analyse_results.csv'
        path.write_text('tomogram,label\na_labelled.mrc,1\nb_labelled.mrc,1\n')
        assert resultsutil.find_results(tmp_path, 'analyse') == {'a': path, 'b': path}

    def test_empty_directory(self, tmp_path):
        assert resultsutil.find_results(tmp_path, 'model') == {}

# ====================
# Define collate tests
# ====================
class TestCollate:
    def test_writes_every_per_tomogram_row(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1, 2])
        _write_analyse(tmp_path, 'b_labelled', [1])
        out = resultsutil.collate(tmp_path, 'analyse', 'json')
        assert out == tmp_path / 'analyse_results_all.json'
        records, params = ioutil.read_results(out)
        assert len(records) == 3 and params['n_files'] == 2

    def test_none_when_directory_holds_no_per_tomogram_files(self, tmp_path):
        assert resultsutil.collate(tmp_path, 'model', 'json') is None

    def test_rerun_does_not_double_count_its_own_output(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1, 2])
        resultsutil.collate(tmp_path, 'analyse', 'json')
        out = resultsutil.collate(tmp_path, 'analyse', 'json')
        assert len(ioutil.read_results(out)[0]) == 2

    def test_includes_files_from_earlier_runs(self, tmp_path):
        _write_model(tmp_path, 'a_labelled', [1])
        resultsutil.collate(tmp_path, 'model', 'json')
        _write_model(tmp_path, 'b_labelled', [1])   # a later run covering only b
        out = resultsutil.collate(tmp_path, 'model', 'json')
        assert len(ioutil.read_results(out)[0]) == 2

    def test_csv_collation_round_trips_through_load_results(self, tmp_path):
        _write_analyse(tmp_path, 'a_labelled', [1, 2], 'csv')
        out = resultsutil.collate(tmp_path, 'analyse', 'csv')
        df = resultsutil.load_results(out, 'analyse')
        assert len(df) == 2 and df['label'].tolist() == [1, 2]

# ====================
# Define join tests
# ====================
class TestJoin:
    def _frames(self):
        analyse = resultsutil.normalise(pd.DataFrame({'tomogram': ['t.mrc'] * 3, 'label': [1, 2, 3]}), 'analyse')
        model = resultsutil.normalise(pd.DataFrame({
            'source_file': ['/x/t_labelled.mrc'] * 2, 'label_id': [1, 9], 'radius': [10.0, 5.0],
            'reliability.is_reliable': [True, False],
        }), 'model')
        return analyse, model

    def test_join_matches_on_stem_and_label_and_counts_unmatched(self):
        analyse, model = self._frames()
        joined, a_only, m_only = resultsutil.join_results(analyse, model)
        assert list(joined['label']) == [1] and (a_only, m_only) == (2, 1)

    def test_attach_masks_unreliable_and_unmatched(self):
        analyse, model = self._frames()
        model.loc[model['label'] == 9, 'label'] = 2   # make the unreliable fit match analyse label 2
        out = resultsutil.attach_fitted_diameter(analyse, model)
        assert out[resultsutil.SIZE_COL].isna().tolist() == [False, True, True]
        assert out[resultsutil.SIZE_COL].iloc[0] == 20.0

    def test_attach_keeps_row_count_with_duplicate_model_rows(self):
        analyse = resultsutil.normalise(pd.DataFrame({'tomogram': ['t.mrc'], 'label': [1]}), 'analyse')
        model = resultsutil.normalise(pd.DataFrame({'source_file': ['/x/t.mrc', '/y/t.mrc'], 'label_id': [1, 1], 'radius': [5.0, 10.0]}), 'model')
        assert len(resultsutil.attach_fitted_diameter(analyse, model)) == 1
