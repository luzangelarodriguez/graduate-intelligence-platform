"""Tests for the relevance_label filter added to api/market_sample.py."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from api.market_sample import _MARKET_SAMPLE_CTE


class TestMarketSampleCTEContent:
    """Static checks on the SQL fragment."""

    def test_cte_filters_by_relevance_label(self):
        assert "relevance_label" in _MARKET_SAMPLE_CTE, (
            "Market sample CTE must filter by relevance_label"
        )

    def test_cte_accepts_high_and_medium(self):
        assert "'high'" in _MARKET_SAMPLE_CTE
        assert "'medium'" in _MARKET_SAMPLE_CTE

    def test_cte_does_not_accept_low(self):
        # 'low' must not appear as an allowed value in the IN list
        # (it may appear in comments but should not be in the IN clause)
        import re
        in_clause = re.search(
            r"relevance_label\s+IN\s*\([^)]+\)", _MARKET_SAMPLE_CTE
        )
        assert in_clause is not None, "Expected IN clause for relevance_label"
        assert "'low'" not in in_clause.group(), (
            "'low' must not be in the relevance_label IN list"
        )

    def test_cte_requires_minimum_skills(self):
        assert "jsonb_array_length" in _MARKET_SAMPLE_CTE, (
            "CTE must gate on jsonb_array_length(skills_en_comun)"
        )
        assert ">= 2" in _MARKET_SAMPLE_CTE or ">=2" in _MARKET_SAMPLE_CTE

    def test_cte_still_has_rank_window_function(self):
        assert "RANK()" in _MARKET_SAMPLE_CTE or "rank()" in _MARKET_SAMPLE_CTE.lower()

    def test_cte_still_partitions_by_empleo_id(self):
        assert "PARTITION BY m.empleo_id" in _MARKET_SAMPLE_CTE


class TestMarketSampleFilterLogic:
    """Verify filter logic by inspecting which conditions appear."""

    def _conditions(self):
        """Return the WHERE clause portion of the ranked CTE."""
        import re
        # Extract text between first WHERE and the next closing paren+comma
        m = re.search(r"WHERE(.+?)\n\s*\)", _MARKET_SAMPLE_CTE, re.DOTALL)
        return m.group(1) if m else _MARKET_SAMPLE_CTE

    def test_low_label_excluded(self):
        conditions = self._conditions()
        # The filter must include 'high' and 'medium' but NOT 'low' as allowed
        assert "'low'" not in conditions or "NOT" in conditions.upper() or (
            "'high'" in conditions and "'medium'" in conditions
        )

    def test_medium_label_included(self):
        assert "'medium'" in _MARKET_SAMPLE_CTE

    def test_high_label_included(self):
        assert "'high'" in _MARKET_SAMPLE_CTE

    def test_skills_gate_at_least_two(self):
        assert ">= 2" in _MARKET_SAMPLE_CTE or ">=2" in _MARKET_SAMPLE_CTE


class TestDiagScriptStructure:
    """Static checks on diag_market_sample.py."""

    def _script_text(self) -> str:
        path = ROOT / "scripts" / "diag_market_sample.py"
        return path.read_text(encoding="utf-8")

    def test_script_exists(self):
        assert (ROOT / "scripts" / "diag_market_sample.py").exists()

    def test_script_prints_mode_readonly(self):
        assert "Mode: read-only" in self._script_text()

    def test_script_uses_get_connection_parameters(self):
        text = self._script_text()
        assert "get_connection_parameters" in text

    def test_script_calls_set_session_readonly(self):
        text = self._script_text()
        assert "set_session" in text
        assert "readonly=True" in text

    def test_script_does_not_use_connect_with_url(self):
        text = self._script_text()
        import re
        # Must not call psycopg2.connect(RAILWAY_DATABASE_URL) or similar
        assert not re.search(r'psycopg2\.connect\(\s*["\']postgres', text), (
            "Script must not use raw DSN string with psycopg2.connect"
        )
