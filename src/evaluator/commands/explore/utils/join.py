'''
=======================================
EValuator: EXPLORE ANALYSE/MODEL JOIN UTILITIES
=======================================
'''

# ====================
# Import external dependencies
# ====================
import pandas as pd

# ====================
# Define join function
# ====================
# join_analyse_model: returns one row per label id, merging analyse's morphology columns with model's fit/reliability columns; both frames come from load_results and hold one tomogram
def join_analyse_model(analyse_df: pd.DataFrame | None, model_df: pd.DataFrame | None) -> tuple[pd.DataFrame, set[str], set[str]]:
    has_analyse = analyse_df is not None and not analyse_df.empty
    has_model = model_df is not None and not model_df.empty
    a_src = set(analyse_df.columns) if has_analyse else set()
    m_src = set(model_df.columns) - {'tomogram'} if has_model else set()
    shared = (a_src & m_src) - {'label', 'stem'}  # pick up _analyse / _model suffixes in the merge
    if has_analyse and has_model:
        # the model frame's tomogram is a join key in all but name: keep analyse's
        joined = analyse_df.merge(
            model_df.drop(columns=['tomogram'], errors='ignore'), on=['stem', 'label'],
            how='outer', suffixes=('_analyse', '_model'),
        )
    elif has_analyse:
        joined = analyse_df.copy()
    elif has_model:
        joined = model_df.drop(columns=['tomogram'], errors='ignore')
    else:
        joined = pd.DataFrame({'label': pd.Series(dtype=int)})
    joined = joined.drop(columns=['stem'], errors='ignore').reset_index(drop=True)
    # seed `include` from analyse's QC when present
    if 'is_vesicle_like' in joined.columns:
        joined['include'] = joined['is_vesicle_like'].fillna(False).astype(bool)
    else:
        joined['include'] = True
    analyse_names: set[str] = set()
    model_names: set[str] = set()
    for c in joined.columns:
        if c == 'include':
            continue
        if c.endswith('_model') or (c in m_src and c not in shared and c not in a_src):
            model_names.add(c)
        else:
            analyse_names.add(c)
    if 'label' in joined.columns:
        analyse_names.add('label')
        model_names.add('label')
    return joined, analyse_names, model_names
