import pytest

from bfm.panel.catalog import MDRM_RE, load_catalog


def test_packaged_catalog_is_valid():
    catalog = load_catalog()
    assert "uninsured_deposits_est" in catalog
    assert catalog["total_assets"].candidates == ("RCFD2170", "RCON2170")
    for var in catalog.values():
        assert all(MDRM_RE.match(c) for c in var.candidates)


def test_rejects_malformed_code(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("variables:\n  x:\n    candidates: [RCON21]\n", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid MDRM"):
        load_catalog(path)
