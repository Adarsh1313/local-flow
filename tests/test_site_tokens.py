"""The landing page inlines the design tokens (one fewer render-blocking request)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_site_inlines_design_tokens():
    design = (ROOT / "design" / "tokens.css").read_text(encoding="utf-8")
    page = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    block = '<style id="tokens">\n' + design + "</style>"
    assert block in page, (
        'paste design/tokens.css into the <style id="tokens"> block of site/index.html'
    )
