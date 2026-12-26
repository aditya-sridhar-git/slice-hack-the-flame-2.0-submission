import importlib.util
from pathlib import Path

import pytest

from engine.fetch import Fetched
from engine.service import build_doc

spec = importlib.util.spec_from_file_location("wording", Path(__file__).parents[2] / "bench" / "wording.py")
wording = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wording)


@pytest.mark.parametrize("name, want, gone, html", wording.CASES, ids=[c[0] for c in wording.CASES])
def test_wording(name, want, gone, html):
    d = build_doc(Fetched("https://example.org/p", 200, "text/html", f"<html><body>{html}</body></html>"))
    codes = {w["code"] for w in d.warnings}
    assert want in codes if want else not codes & {"injection", "login_required", "outdated"}
    assert not gone or gone not in " ".join(s.content for s in d.slices).lower()
