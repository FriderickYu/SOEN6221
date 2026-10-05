"""Shared matplotlib style: validated categorical palette (fixed order), thin marks, recessive axes."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT2 = "#52514e"
MUTED = "#8a8984"
GRID = "#e8e7e3"
GRAY = "#a3a29c"      # neutral / baseline series

# harness types keep the same color in every figure (validated all-pairs, light mode)
TYPE_COLOR = {"TOOL": "#2a78d6", "WORKFLOW_ORCHESTRATION": "#eb6834", "RUNTIME_PROMPT_INSTRUCTION": "#1baf7a"}
TYPE_LABEL = {"TOOL": "Tool", "WORKFLOW_ORCHESTRATION": "Workflow / orchestration",
              "RUNTIME_PROMPT_INSTRUCTION": "Runtime prompt / instruction"}
TYPES = list(TYPE_COLOR)
# sequential blue ramp (ordinal use: start at step 250)
BLUES = ["#86b6ef", "#5598e7", "#2a78d6", "#1c5cab", "#104281"]


def setup() -> None:
    plt.rcParams.update({
        "font.family": "Segoe UI", "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "semibold",
        "axes.titlelocation": "left", "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "axes.linewidth": 1,
        "xtick.color": TEXT2, "ytick.color": TEXT2, "xtick.major.size": 0, "ytick.major.size": 0,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1, "axes.axisbelow": True,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "text.color": TEXT, "legend.frameon": False, "figure.dpi": 110, "savefig.dpi": 200,
        "axes.spines.top": False, "axes.spines.right": False,
    })


def finish(fig, ax, path, subtitle: str | None = None) -> None:
    if subtitle:
        ax.text(0, 1.02, subtitle, transform=ax.transAxes, color=TEXT2, fontsize=9, va="bottom")
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
