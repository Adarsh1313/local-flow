"""The landing page ships its own copy of the design tokens (Vercel serves only site/)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_site_tokens_match_design_tokens():
    design = (ROOT / "design" / "tokens.css").read_text(encoding="utf-8")
    site = (ROOT / "site" / "tokens.css").read_text(encoding="utf-8")
    assert site == design, "copy design/tokens.css to site/tokens.css"
