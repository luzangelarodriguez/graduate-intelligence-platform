"""
Unit tests for feat/workflow-matching-manual:
  1. YAML structure of matching-manual.yml
  2. Mode line emitted by run_semantic_matching.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

ROOT_DIR = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = ROOT_DIR / ".github" / "workflows" / "matching-manual.yml"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_workflow() -> dict:
    with open(WORKFLOW_PATH) as f:
        data = yaml.safe_load(f)
    # 'on' is parsed as Python True by PyYAML
    trigger = data.get(True) or data.get("on")
    return data, trigger


# ---------------------------------------------------------------------------
# Workflow YAML structure
# ---------------------------------------------------------------------------

class TestMatchingWorkflowStructure:
    def setup_method(self):
        self.data, self.trigger = _load_workflow()
        self.job = self.data["jobs"]["matching"]

    def test_workflow_dispatch_only(self):
        """Only workflow_dispatch — no schedule, push or pull_request."""
        assert set(self.trigger.keys()) == {"workflow_dispatch"}

    def test_required_inputs_present(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert "program_id" in inputs
        assert "dry_run" in inputs
        assert "show_gap" in inputs
        assert "refresh_views" in inputs
        assert "debug_domain" in inputs

    def test_program_id_is_required(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["program_id"].get("required") is True

    def test_dry_run_default_true(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["dry_run"].get("default") is True

    def test_show_gap_default_true(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["show_gap"].get("default") is True

    def test_refresh_views_default_false(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["refresh_views"].get("default") is False

    def test_concurrency_cancel_in_progress_false(self):
        """A new run must wait, never cancel an active DB write."""
        conc = self.data.get("concurrency", {})
        assert conc.get("cancel-in-progress") is False

    def test_timeout_60_minutes(self):
        assert self.job.get("timeout-minutes") == 60

    def test_python_version_313(self):
        setup_step = next(
            s for s in self.job["steps"] if s.get("name") == "Set up Python"
        )
        assert setup_step["with"]["python-version"] == "3.13"

    def test_matching_step_has_shell_bash(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        assert step.get("shell") == "bash"

    def test_matching_step_has_pipefail(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        assert "set -euo pipefail" in step["run"]

    def test_railway_url_always_injected(self):
        """
        Unlike acquisition-manual.yml, the secret must be injected in BOTH
        dry-run and live mode because connect() is called unconditionally.
        The step-level env must reference the secret without a conditional.
        """
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        env = step.get("env", {})
        db_val = env.get("RAILWAY_DATABASE_URL", "")
        # Must reference the secret directly, NOT behind a dry_run conditional
        assert "secrets.RAILWAY_DATABASE_URL" in db_val
        assert "dry_run" not in db_val, (
            "RAILWAY_DATABASE_URL must NOT be conditional on dry_run — "
            "the script always needs DB access to load programs and jobs."
        )

    def test_program_id_validation_in_script(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        assert "[0-9]" in step["run"], "program_id must be validated as numeric"

    def test_artifact_upload_present(self):
        upload_step = next(
            (s for s in self.job["steps"] if s.get("name", "").startswith("Upload")),
            None,
        )
        assert upload_step is not None
        assert upload_step.get("if") == "always()"
        assert upload_step["with"].get("retention-days") == 7

    def test_refresh_views_step_conditional_on_both_flags(self):
        refresh_step = next(
            (s for s in self.job["steps"] if "Refresh" in s.get("name", "")),
            None,
        )
        assert refresh_step is not None
        cond = refresh_step.get("if", "")
        assert "refresh_views" in cond
        assert "dry_run" in cond

    # -- debug_domain tests ---------------------------------------------------

    def test_debug_domain_input_exists(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert "debug_domain" in inputs

    def test_debug_domain_is_not_required(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["debug_domain"].get("required") is not True

    def test_debug_domain_default_is_empty_string(self):
        inputs = self.trigger["workflow_dispatch"]["inputs"]
        assert inputs["debug_domain"].get("default", "") == ""

    def test_debug_domain_env_var_injected_in_step(self):
        """SM_DEBUG_DOMAIN must be set in the job-level env from the input."""
        job_env = self.job.get("env", {})
        assert "SM_DEBUG_DOMAIN" in job_env, (
            "SM_DEBUG_DOMAIN must be in job env so the step can read it safely "
            "(never interpolated directly into shell commands)"
        )

    def test_debug_domain_regex_validation_in_step(self):
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        run = step["run"]
        assert "SM_DEBUG_DOMAIN" in run, "SM_DEBUG_DOMAIN must be used in the step"
        assert "[a-z_]" in run, "debug_domain must be validated with [a-z_] regex"

    def test_debug_domain_forces_dry_run(self):
        """When debug_domain is set, the step must override dry_run to true."""
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        run = step["run"]
        # The script must have logic that forces effective dry-run when debug_domain is set
        assert "EFFECTIVE_DRY_RUN" in run or (
            "SM_DEBUG_DOMAIN" in run and "dry-run" in run
        ), (
            "When debug_domain is set, the step must force dry-run regardless of dry_run input"
        )

    def test_debug_domain_passed_via_env_not_interpolated(self):
        """--debug-domain value must come from an env var, never be shell-interpolated."""
        step = next(
            s for s in self.job["steps"] if s.get("name") == "Run semantic matching"
        )
        run = step["run"]
        # The env var SM_DEBUG_DOMAIN must be referenced in the args, not the raw input
        assert "--debug-domain" in run
        # Must reference the env var, not interpolate the GitHub expression directly
        assert "${{ github.event.inputs.debug_domain }}" not in run, (
            "--debug-domain value must be passed via env var $SM_DEBUG_DOMAIN, "
            "not via direct GitHub expression interpolation"
        )


# ---------------------------------------------------------------------------
# Mode line in run_semantic_matching.py
# ---------------------------------------------------------------------------

def _mock_open_write():
    """Return a mock that acts as a writable context manager."""
    from unittest.mock import mock_open
    return mock_open()


class TestMatchingScriptModeLine:
    """run_semantic_matching.main() must print 'Mode: dry-run' or 'Mode: live'."""

    def _make_patches(self, *, dry_run: bool):
        """Common patches to avoid DB and filesystem access."""
        patches = [
            patch("scripts.run_semantic_matching.connect", return_value=MagicMock()),
            # Return empty list; skip --program-id so _filter_programs returns []
            patch("scripts.run_semantic_matching.load_programs", return_value=[]),
            patch("scripts.run_semantic_matching.load_jobs", return_value=[]),
            patch("scripts.run_semantic_matching.run_matching", return_value=[]),
            patch("pathlib.Path.mkdir"),
        ]
        if not dry_run:
            # live mode: no results → save_matches path is never entered
            pass
        return patches

    def test_dry_run_prints_mode_dry_run(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.run_semantic_matching import main
        from unittest.mock import mock_open as _mock_open

        with (
            patch("scripts.run_semantic_matching.connect", return_value=MagicMock()),
            patch("scripts.run_semantic_matching.load_programs", return_value=[]),
            patch("scripts.run_semantic_matching.load_jobs", return_value=[]),
            patch("scripts.run_semantic_matching.run_matching", return_value=[]),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            # No --program-id: _filter_programs returns [] without sys.exit
            main(["--dry-run"])

        captured = capsys.readouterr()
        assert "Mode: dry-run" in captured.out

    def test_live_prints_mode_live(self, capsys):
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.run_semantic_matching import main
        from unittest.mock import mock_open as _mock_open

        with (
            patch("scripts.run_semantic_matching.connect", return_value=MagicMock()),
            patch("scripts.run_semantic_matching.load_programs", return_value=[]),
            patch("scripts.run_semantic_matching.load_jobs", return_value=[]),
            patch("scripts.run_semantic_matching.run_matching", return_value=[]),
            patch("pathlib.Path.mkdir"),
            patch("builtins.open", _mock_open()),
        ):
            # No --program-id; no results → DB write block skipped
            main([])

        captured = capsys.readouterr()
        assert "Mode: live" in captured.out

    def test_mode_line_printed_before_db_connect(self, capsys):
        """Mode line must appear in stdout even if connect() raises."""
        sys.path.insert(0, str(ROOT_DIR))
        from scripts.run_semantic_matching import main

        with pytest.raises(RuntimeError, match="no db"):
            with patch("scripts.run_semantic_matching.connect",
                       side_effect=RuntimeError("no db")):
                main(["--dry-run"])

        captured = capsys.readouterr()
        assert "Mode: dry-run" in captured.out
