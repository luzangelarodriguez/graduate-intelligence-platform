"""Static test: get_programs_catalog uses only microcurriculos in _BASE_WHERE."""
import re
import pathlib

API_MAIN = pathlib.Path(__file__).parent.parent.parent / "api" / "main.py"


def _extract_base_where(src: str) -> str:
    """Extract the _BASE_WHERE string literal from get_programs_catalog."""
    # Find the function and extract the _BASE_WHERE block
    fn_start = src.find("def get_programs_catalog()")
    assert fn_start != -1, "_BASE_WHERE must be inside get_programs_catalog"
    fn_src = src[fn_start : fn_start + 2000]
    bw_start = fn_src.find("_BASE_WHERE")
    assert bw_start != -1, "_BASE_WHERE must exist in get_programs_catalog"
    return fn_src[bw_start:]


class TestProgramsCatalogSQL:
    SRC = API_MAIN.read_text(encoding="utf-8")

    def test_base_where_uses_microcurriculos(self):
        """_BASE_WHERE must reference the microcurriculos table."""
        bw = _extract_base_where(self.SRC)
        assert "microcurriculos" in bw, "_BASE_WHERE must reference microcurriculos"

    def test_base_where_does_not_use_ml_program_job_matches(self):
        """_BASE_WHERE must NOT reference ml_program_job_matches (programs without
        microcurrículos must not appear in the selector)."""
        bw = _extract_base_where(self.SRC)
        # The variable is defined once and reused for both queries; check only the
        # definition up to the first closing triple-quote or end of the assignment.
        definition_end = bw.find('"""', bw.find('"""') + 3) + 3 if '"""' in bw else len(bw)
        definition = bw[:definition_end]
        assert "ml_program_job_matches" not in definition, (
            "_BASE_WHERE must not reference ml_program_job_matches; "
            "only programs with microcurrículos should appear in the catalog"
        )

    def test_base_where_uses_specialization_id_column(self):
        """The microcurriculos join must use the real column name 'specialization_id'."""
        bw = _extract_base_where(self.SRC)
        assert "specialization_id" in bw, (
            "_BASE_WHERE must use microcurriculos.specialization_id (not especializacion_id)"
        )
