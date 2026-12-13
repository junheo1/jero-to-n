"""Mermaid path end to end, and re-checking every earlier instruction after each change request."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from slidekit import config

BUNDLE = Path(__file__).resolve().parent.parent
SCRIPTS = BUNDLE / "scripts"
INIT = ('%%{init: {"theme":"base","htmlLabels":false,"markdownAutoWrap":false,'
        '"flowchart":{"htmlLabels":false,"curve":"linear"},'
        '"themeVariables":{"fontFamily":"Pretendard","primaryColor":"#F1F1F5",'
        '"primaryBorderColor":"#4C4A49","lineColor":"#4C4A49","primaryTextColor":"#2B2A29"}}}%%')
HOT = "classDef hot fill:#FFF3D6,stroke:#062052,stroke-width:2px,color:#062052"

tools = config.load()["tools"]
pytestmark = pytest.mark.skipif(not Path(tools["mmdc"]).exists() or not shutil.which("node"),
                                reason="mermaid-cli or node missing")


def render(fig_dir, body):
    (fig_dir / "src/f.mmd").write_text(INIT + "\n" + body + "\n", encoding="utf-8")
    r = subprocess.run([str(SCRIPTS / "mermaid_figure.sh"), str(fig_dir / "src/f.mmd"), str(fig_dir / "out"),
                        "--width-in", "8"], capture_output=True, text=True, timeout=240)
    assert r.returncode == 0, r.stderr


def check(fig_dir, reqs):
    spec = {"source": "figures/src/f.mmd", "svg": "figures/out/f.svg", "slot_in": [8, 3], "min_pt": 10,
            "requirements": reqs}
    (fig_dir / "f.fig.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    r = subprocess.run([sys.executable, str(SCRIPTS / "check_figure.py"), str(fig_dir / "f.fig.yaml")],
                       capture_output=True, text=True)
    return r.returncode, r.stdout


def test_change_requests_keep_earlier_requirements(tmp_path):
    fig = tmp_path / "figures"
    (fig / "src").mkdir(parents=True)
    reqs = [{"id": "r1", "text": "flow ends in miss", "check": {"label": "miss"}},
            {"id": "r2", "text": "miss is highlighted", "check": {"color": "#FFF3D6"}}]
    render(fig, f"flowchart LR\n  E[엔진] --> M[miss]\n  {HOT}\n  class M hot")
    code, out = check(fig, reqs)
    assert code == 0, out
    svg = (fig / "out/f.svg").read_text(encoding="utf-8")
    assert "<style" not in svg and "foreignObject" not in svg and "<polygon" in svg

    # request 2: add prefill; the earlier two still hold
    reqs.append({"id": "r3", "text": "engine also goes to prefill", "check": {"label": "prefill"}})
    render(fig, f"flowchart LR\n  E[엔진] --> M[miss]\n  E --> F[prefill]\n  {HOT}\n  class M hot")
    code, out = check(fig, reqs)
    assert code == 0, out

    # request 3 done carelessly (highlight dropped): the re-check catches the broken r2
    reqs.append({"id": "r4", "text": "rename engine", "check": {"label": "추론 엔진"}})
    render(fig, "flowchart LR\n  E[추론 엔진] --> M[miss]\n  E --> F[prefill]")
    code, out = check(fig, reqs)
    assert code == 1 and "FAIL r2" in out and "PASS r4" in out
