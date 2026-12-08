'''
=======================================
EValuator: EXPLORE LAUNCH ORCHESTRATION
=======================================
'''

# ====================
# Import external dependencies
# ====================
from pathlib import Path

# ====================
# Import EValuator explore utilities
# ====================
from evaluator.commands.explore.utils import dispatch

# ====================
# Define launch function
# ====================
def launch_explore(root: Path, port: int, streamlit_bin: Path | None) -> None:
    streamlit_bin = dispatch.resolve_streamlit(streamlit_bin)
    port = dispatch.resolve_port(port)
    dispatch.dispatch(streamlit_bin, root_dir=root, port=port)
