from pathlib import Path

import pytest

from invoice_hitl.generator import generate


@pytest.fixture(scope="session")
def invoices_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("invoices")
    generate(out, n=9, seed=7)
    return out
