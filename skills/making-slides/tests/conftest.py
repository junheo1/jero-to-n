import os
import subprocess
import sys
import tempfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUNDLE))

# Tests run on a generated sample profile (python-pptx default template), never on a company template.
_PROFILE = Path(tempfile.mkdtemp(prefix="ms-profile-")) / "sample"
subprocess.run([sys.executable, str(BUNDLE / "scripts/make_sample_profile.py"), str(_PROFILE)],
               check=True, capture_output=True)
os.environ["MAKING_SLIDES_PROFILE"] = str(_PROFILE)
SAMPLE_PROFILE = _PROFILE
