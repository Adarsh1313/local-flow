"""The Colab notebook ships with no data, no outputs and code that at least parses."""
import ast
import json
import re
from pathlib import Path

NB = Path(__file__).parent.parent / "notebooks" / "voice_finetune.ipynb"


def cells():
    return json.loads(NB.read_text(encoding="utf-8"))["cells"]


def test_it_holds_no_outputs_and_no_run_counts():
    for c in cells():
        if c["cell_type"] == "code":
            assert c["outputs"] == [] and c["execution_count"] is None


def test_it_holds_no_recordings_or_personal_text():
    text = NB.read_text(encoding="utf-8")
    assert not re.search(r"\d{8}-\d{6}-\d{6}", text)           # a clip name
    assert "@" not in text.replace("@property", "")            # no addresses or handles
    assert len(text) < 40_000


def test_every_code_cell_parses_once_colab_magics_are_removed():
    for c in cells():
        if c["cell_type"] == "code":
            src = "".join(l for l in c["source"] if not l.lstrip().startswith(("!", "%")))
            ast.parse(src)


def test_training_settings_follow_the_decisions():
    src = "".join("".join(c["source"]) for c in cells() if c["cell_type"] == "code")
    assert 'nemo_toolkit[asr]==2.7.3' in src and "MAX_HOURS" in src
    assert "1e-5" in src and "bf16-mixed" in src and "resume_if_exists=True" in src
