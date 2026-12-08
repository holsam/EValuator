'''
=======================================
EValuator: ANALYSE/MODEL RESULTS PLOTTING
=======================================
'''

# ====================
# Import external dependencies
# ====================
import typer
from pathlib import Path
from typing import Annotated, Optional

# ====================
# Import EValuator utilities
# ====================
from evaluator.commands.plot.utils.input import parse_agreement

# ====================
# Initialise typer as evaluatorPlot
# ====================
evaluatorPlot = typer.Typer(
    add_completion=False,
)

VALID_SECTIONS = ["distributions", "qc", "scatter", "correlations", "concordance", "reliability", "agreement", "compare"]

@evaluatorPlot.command(help='Generate plots from evaluator analyse and/or model output', rich_help_panel='Component Analysis')
def plot(
    analyse_input: Annotated[
        Optional[Path],
        typer.Option('--analyse', help='Path to analyse results (a results file or the analyse output directory), or a sample sheet referencing multiple', exists=True, file_okay=True, dir_okay=True, readable=True)
    ] = None,
    model_input: Annotated[
        Optional[Path],
        typer.Option('--model', help='Path to model results (a results file or the model output directory), or a sample sheet referencing multiple', exists=True, file_okay=True, dir_okay=True, readable=True)
    ] = None,
    output: Annotated[
        Path,
        typer.Option('-o', '--out-dir', help='Path to output directory, outputs written under ".../evaluator/plot/"', file_okay=False, dir_okay=True, writable=True)
    ] = Path('.'),
    section: Annotated[
        Optional[list[str]],
        typer.Option('--section', help=f"Section(s) to run: {', '.join(VALID_SECTIONS)} (repeatable)")
    ] = None,
    all_sections: Annotated[
        bool,
        typer.Option('--all', help='Run every applicable section')
    ] = False,
    overwrite: Annotated[
        bool,
        typer.Option('--overwrite', help='Overwrite existing section outputs instead of skipping them')
    ] = False,
    include_flagged: Annotated[
        bool,
        typer.Option('--include-flagged', help='Include components flagged as non-vesicle-like instead of excluding them')
    ] = False,
    agreement: Annotated[
        Optional[list[str]],
        typer.Option('--agreement', help='Bland-Altman plot for a pair of measurements (repeatable)')
    ] = None,
):
    '''
    Generate plots and summary tables from `analyse` and/or `model` output.
    '''
    # lazy import so the CLI starts without the plot extra (plotly)
    from evaluator.commands.plot import plot as plotFuncs
    if analyse_input is None and model_input is None:
        raise typer.BadParameter('At least one of --analyse or --model must be provided.')
    try:
        agreement_pairs = parse_agreement(agreement or [])
    except ValueError as e:
        raise typer.BadParameter(str(e))
    plotFuncs.run_plot(
        analyse_input,
        model_input,
        output,
        sections=section,
        all_sections=all_sections,
        overwrite=overwrite,
        include_flagged=include_flagged,
        agreement=agreement_pairs,
    )
