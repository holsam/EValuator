'''
Unit tests for static figure export and regeneration
'''

# Import external dependencies
import mrcfile, numpy, pandas, pytest
from PIL import Image
from pathlib import Path

# Import internal EValuator objects
from evaluator.commands.visualise.utils import export as exportutil
from evaluator.commands.visualise.utils import render as renderutil
from evaluator.utils import mrc as mrcutil
from evaluator.utils.config import VisualiseConfig

# PARAMS: visualise settings for the tests
PARAMS = VisualiseConfig(overlay_style='both', n_slices=4, fps=5, downsample=2, colourmap='tab20', alpha_fill=0.35, contour_linewidth=1.0, label_fontsize=6, figure_dpi=100, export_scale=2.0)

# write_inputs: tomogram, labelled volume and analyse csv for one sphere of radius 8 voxels at 2 nm per voxel
def write_inputs(folder: Path, labelled_name: str = 'lab.mrc') -> tuple[Path, Path, Path]:
    zz, yy, xx = numpy.indices((20, 40, 60))
    labelled = (((zz - 10) ** 2 + (yy - 20) ** 2 + (xx - 30) ** 2) <= 64).astype(numpy.float32)
    tomo = numpy.random.default_rng(0).normal(size=labelled.shape).astype(numpy.float32)
    tomo_path, lab_path, csv_path = folder / 'tomo.mrc', folder / labelled_name, folder / 'results.csv'
    for path, data in zip((tomo_path, lab_path), (tomo, labelled)):
        with mrcfile.new(str(path), overwrite=True) as mrc:
            mrc.set_data(data)
            mrc.voxel_size = 20.0
    pandas.DataFrame([{'tomogram': labelled_name, 'label': 1, 'equiv_diameter_nm': 32.0, 'measurement_units': 'nm', 'voxel_size_nm': 2.0}]).to_csv(csv_path, index=False)
    return tomo_path, lab_path, csv_path

# export: write inputs and export slice 10 in a format
def export(folder: Path, fmt: str, layers: renderutil.Layers | None = None) -> Path:
    tomogram, labelled, csv = write_inputs(folder)
    tomo, _ = mrcutil.readMRCFile(tomogram)
    lab, voxel_size_nm = mrcutil.readMRCFile(labelled)
    scene = renderutil.make_scene(tomo, lab, renderutil.read_table(csv, 'lab.mrc'), voxel_size_nm, PARAMS)
    layers = layers or renderutil.Layers(segmentation=True, diameters=True, diameter_text=True, scale_bar=True)
    return exportutil.export_figure(scene, 10, layers, PARAMS, folder / f'fig.{fmt}', tomogram=tomogram, labelled=labelled, csv=csv, table_name='lab.mrc')

# Define export_figure tests
class TestExportFigure:
    def test_png_is_export_scale_times_the_image(self, tmp_path):
        assert Image.open(export(tmp_path, 'png')).size == (120, 80)

    def test_svg_keeps_overlay_text_as_text(self, tmp_path):
        svg = export(tmp_path, 'svg').read_text()
        assert '1: 32 nm' in svg and '20 nm' in svg and svg.count('<image') <= 2

    def test_pdf_is_written(self, tmp_path):
        assert export(tmp_path, 'pdf').read_bytes().startswith(b'%PDF')

    def test_unsupported_format_raises(self, tmp_path):
        with pytest.raises(ValueError, match='unsupported'):
            export(tmp_path, 'jpg')

    def test_sidecar_records_inputs_slice_and_layers(self, tmp_path):
        out = export(tmp_path, 'png', renderutil.Layers(diameters=True))
        sidecar = exportutil.FigureSidecar.model_validate_json((tmp_path / 'fig.png.json').read_text())
        assert sidecar.slice == 10 and sidecar.figure == out.name
        assert sidecar.layers == {'segmentation': False, 'diameters': True, 'diameter_text': False, 'scale_bar': False}
        assert sidecar.params.export_scale == 2.0 and sidecar.labelled == (tmp_path / 'lab.mrc').resolve()

    def test_formats_do_not_share_a_sidecar(self, tmp_path):
        export(tmp_path, 'png')
        export(tmp_path, 'svg')
        assert (tmp_path / 'fig.png.json').exists() and (tmp_path / 'fig.svg.json').exists()

# Define regenerate tests
class TestRegenerate:
    def test_regenerated_png_matches_the_original(self, tmp_path):
        out = export(tmp_path, 'png')
        before = numpy.asarray(Image.open(out))
        out.unlink()
        again = exportutil.regenerate(tmp_path / 'fig.png.json')
        assert again == out and numpy.array_equal(numpy.asarray(Image.open(again)), before)

    def test_out_dir_redirects_the_figure(self, tmp_path):
        export(tmp_path, 'png')
        other = tmp_path / 'other'
        other.mkdir()
        assert exportutil.regenerate(tmp_path / 'fig.png.json', out_dir=other).parent == other

    def test_gzipped_labelled_regenerates(self, tmp_path):
        tomogram, labelled, csv = write_inputs(tmp_path, 'lab.mrc.gz')
        tomo, _ = mrcutil.readMRCFile(tomogram)
        lab, voxel_size_nm = mrcutil.readMRCFile(labelled)
        scene = renderutil.make_scene(tomo, lab, renderutil.read_table(csv, 'lab.mrc.gz'), voxel_size_nm, PARAMS)
        exportutil.export_figure(scene, 10, renderutil.Layers(segmentation=True), PARAMS, tmp_path / 'fig.png', tomogram=tomogram, labelled=labelled, csv=csv, table_name='lab.mrc.gz')
        (tmp_path / 'fig.png').unlink()
        assert exportutil.regenerate(tmp_path / 'fig.png.json').exists()

    def test_sidecar_without_labelled_regenerates(self, tmp_path):
        tomogram, _, csv = write_inputs(tmp_path)
        # centroid columns stand in for the labelled volume
        table = pandas.read_csv(csv)
        table[['centroid_z_vox', 'centroid_y_vox', 'centroid_x_vox']] = [10, 20, 30]
        table.to_csv(csv, index=False)
        tomo, _ = mrcutil.readMRCFile(tomogram)
        scene = renderutil.make_scene(tomo, None, renderutil.read_table(csv, 'lab.mrc'), 20.0, PARAMS)
        exportutil.export_figure(scene, 10, renderutil.Layers(diameters=True), PARAMS, tmp_path / 'fig.png', tomogram=tomogram, labelled=None, csv=csv, table_name='lab.mrc')
        assert exportutil.FigureSidecar.model_validate_json((tmp_path / 'fig.png.json').read_text()).labelled is None
        (tmp_path / 'fig.png').unlink()
        assert exportutil.regenerate(tmp_path / 'fig.png.json').exists()

# Define sidecar model field tests
class TestSidecarModel:
    def test_sidecar_without_model_loads_with_none(self):
        sidecar = exportutil.FigureSidecar(tomogram=Path('t.mrc'), labelled=None, csv=Path('c.csv'), table_name='l.mrc', slice=0, layers={}, params=PARAMS, figure='f.png', evaluator_version='x')
        assert sidecar.model is None

    def test_old_sidecar_json_without_model_still_validates(self):
        old = '{"tomogram": "t.mrc", "labelled": null, "csv": "c.csv", "table_name": "l.mrc", "slice": 0, "layers": {}, "params": %s, "figure": "f.png", "evaluator_version": "x"}' % PARAMS.model_dump_json()
        assert exportutil.FigureSidecar.model_validate_json(old).model is None
