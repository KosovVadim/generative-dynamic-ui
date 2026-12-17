from pathlib import Path

import pytest

from backend.adapters import Documents
from backend.contracts import Evidence
from backend.domain import Problem
from rag.ingest import _parse_pdf


def test_indexed_pdf_text_resolves_only_on_original_page(tmp_path):
    path = Path(__file__).resolve().parents[2] / "data/docs/us_cfr_2024/US_CFR_2024_part_250.pdf"
    docs = Documents(tmp_path)
    segment = _parse_pdf(path)[0]
    hit = Evidence(id="test", version=docs.register(path), title="CFR",
                   page=segment.page, excerpt=" ".join(segment.text.split())[:3500])
    assert docs.resolve(hit) == hit.model_dump()
    for change in ({"page": 2}, {"excerpt": "fabricated quotation"}):
        with pytest.raises(Problem) as failure:
            docs.resolve(hit.model_copy(update=change))
        assert failure.value.code == "invalid_excerpt"
