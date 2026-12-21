from pathlib import Path

ROOT = Path(__file__).parents[1]
WEB = ROOT / "web"


def test_print_pdf_action_is_gated_on_a_real_uploaded_file() -> None:
    html = (WEB / "index.html").read_text(encoding="utf-8")
    app = (WEB / "app.js").read_text(encoding="utf-8")

    assert 'id="print-button"' in html
    assert "Печать / PDF" in html
    assert 'id="print-generated-at"' in html
    assert 'printButton.classList.toggle("hidden", !analyzedFile);' in app
    assert "function printCurrentReport()" in app
    assert "if (!analyzedFile) return;" in app
    assert "window.print();" in app


def test_print_stylesheet_uses_readable_a4_landscape_layout() -> None:
    css = (WEB / "styles.css").read_text(encoding="utf-8")

    assert "@media print" in css
    assert "size: A4 landscape;" in css
    assert ".topbar" in css
    assert ".workspace" in css
    assert ".results thead" in css
    assert "display: table-header-group;" in css
    assert ".results tr" in css
    assert "break-inside: avoid;" in css
