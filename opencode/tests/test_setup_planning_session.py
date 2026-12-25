"""Tests for setup-planning-session.py script."""

import pytest
import subprocess
import json
import os
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent / "skills" / "deep-plan"


class TestSetupPlanningSession:
    """Tests for setup-planning-session.py script."""

    @pytest.fixture
    def script_path(self):
        """Return path to setup-planning-session.py."""
        return SKILL_ROOT / "scripts" / "checks" / "setup-planning-session.py"

    @pytest.fixture
    def plugin_root(self):
        """Return path to plugin root."""
        return SKILL_ROOT

    @pytest.fixture
    def run_script(self, script_path, plugin_root, tmp_path):
        """Factory fixture to run setup-planning-session.py."""
        def _run(file_path: str, timeout=10, extra_args=None, env_overrides=None):
            """Run the script with given file path."""
            env = os.environ.copy()
            env["DEEP_PLAN_ROOT"] = str(plugin_root)
            env["HOME"] = str(tmp_path)  # Isolate any home-dir writes to tmp_path
            if env_overrides:
                env.update(env_overrides)

            cmd = [
                "uv", "run", str(script_path),
                "--file", file_path,
                "--plugin-root", str(plugin_root),
            ]
            if extra_args:
                cmd.extend(extra_args)

            result = subprocess.run(
                cmd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return result
        return _run

    # --- Basic input validation tests ---

    def test_requires_file_arg(self, script_path, plugin_root):
        """Should fail when --file is not provided."""
        result = subprocess.run(
            ["uv", "run", str(script_path), "--plugin-root", str(plugin_root)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 2
        assert "required" in result.stderr.lower() or "--file" in result.stderr

    def test_requires_plugin_root_arg(self, script_path, tmp_path):
        """Should fail when --plugin-root is not provided."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = subprocess.run(
            ["uv", "run", str(script_path), "--file", str(spec_file)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode == 2
        assert "required" in result.stderr.lower() or "--plugin-root" in result.stderr

    def test_rejects_directory_input(self, run_script, tmp_path):
        """Should fail when a directory is passed instead of a file."""
        result = run_script(str(tmp_path))

        assert result.returncode == 1
        output = json.loads(result.stdout)

        assert output["success"] is False
        assert output["mode"] == "error"
        assert "directory" in output["error"].lower()

    # --- New session tests ---

    def test_new_session_with_existing_spec(self, run_script, tmp_path):
        """Should return new mode for existing spec with no planning files."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# My Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["success"] is True
        assert output["mode"] == "new"
        assert output["planning_dir"] == str(tmp_path)
        assert output["initial_file"] == str(spec_file)
        # New sessions start at step 6 (codebase research decision)
        assert output["resume_from_step"] == 6

    def test_fails_with_nonexistent_spec(self, run_script, tmp_path):
        """Should fail if spec file doesn't exist."""
        spec_file = tmp_path / "nonexistent.md"

        result = run_script(str(spec_file))

        assert result.returncode == 1
        output = json.loads(result.stdout)

        assert output["success"] is False
        assert "not found" in output["error"].lower()

    def test_fails_with_empty_spec(self, run_script, tmp_path):
        """Should fail if spec file is empty."""
        spec_file = tmp_path / "empty.md"
        spec_file.write_text("")  # Empty file

        result = run_script(str(spec_file))

        assert result.returncode == 1
        output = json.loads(result.stdout)

        assert output["success"] is False
        assert "empty" in output["error"].lower()

    # --- Resume detection tests ---

    def test_detects_resume_from_research_file(self, run_script, tmp_path):
        """Should detect resume when claude-research.md exists."""
        (tmp_path / "claude-research.md").write_text("# Research")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 8  # After research, resume at interview

    def test_detects_resume_from_interview_file(self, run_script, tmp_path):
        """Should detect resume when claude-interview.md exists."""
        (tmp_path / "claude-interview.md").write_text("# Interview")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 10  # After interview, resume at write spec

    def test_detects_resume_from_plan_file(self, run_script, tmp_path):
        """Should detect resume when claude-plan.md exists (with prerequisites)."""
        # Include prerequisites: interview -> spec -> plan
        (tmp_path / "claude-interview.md").write_text("# Interview")
        (tmp_path / "claude-spec.md").write_text("# Spec")
        (tmp_path / "claude-plan.md").write_text("# Plan")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 12  # After plan, resume at context check

    def test_detects_complete_workflow(self, run_script, tmp_path):
        """Should detect complete when ALL sections are written (with prerequisites)."""
        # Include all prerequisites
        (tmp_path / "claude-interview.md").write_text("# Interview")
        (tmp_path / "claude-spec.md").write_text("# Spec")
        (tmp_path / "claude-plan.md").write_text("# Plan")
        (tmp_path / "claude-plan-tdd.md").write_text("# TDD Plan")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        # Index defines one section with SECTION_MANIFEST block, and that section exists
        index_content = """<!-- SECTION_MANIFEST
section-01-setup
END_MANIFEST -->

# Index
"""
        (sections_dir / "index.md").write_text(index_content)
        (sections_dir / "section-01-setup.md").write_text("# Section 1")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["mode"] == "complete"
        # Section progress details are no longer in output (simplified)
        # Just verify mode is correct

    def test_detects_partial_sections(self, run_script, tmp_path):
        """Should detect resume at step 19 when sections are partially complete (with prerequisites)."""
        # Include all prerequisites
        (tmp_path / "claude-interview.md").write_text("# Interview")
        (tmp_path / "claude-spec.md").write_text("# Spec")
        (tmp_path / "claude-plan.md").write_text("# Plan")
        (tmp_path / "claude-plan-tdd.md").write_text("# TDD Plan")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        # Index defines 3 sections with SECTION_MANIFEST block, but only 1 is complete
        index_content = """<!-- SECTION_MANIFEST
section-01-setup
section-02-api
section-03-tests
END_MANIFEST -->

# Index

## Sections

| Section | Depends On |
|---------|------------|
| section-01-setup | - |
| section-02-api | section-01 |
| section-03-tests | section-02 |
"""
        (sections_dir / "index.md").write_text(index_content)
        (sections_dir / "section-01-setup.md").write_text("# Section 1")
        # section-02 and section-03 are NOT created
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert output["mode"] == "resume"
        # Step 19 = Write section files (index exists, need to write remaining sections)
        assert output["resume_from_step"] == 19
        # Section progress details are in the message, not separate field
        assert "1/3" in output["message"]

    # --- Session config tests ---

    def test_creates_session_config(self, run_script, tmp_path, plugin_root):
        """Should create session config file in planning directory."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        # Verify JSON output is valid
        json.loads(result.stdout)

        # Config file should exist (config_created no longer in output)
        config_path = tmp_path / "deep_plan_config.json"
        assert config_path.exists()

        # Config should have required session keys
        import json as json_module
        config = json_module.loads(config_path.read_text())
        assert config["plugin_root"] == str(plugin_root)
        assert config["planning_dir"] == str(tmp_path)
        assert config["initial_file"] == str(spec_file)

        # Config should also include global config settings (copied from plugin's config.json)
        assert "context" in config
        assert "check_enabled" in config["context"]
        assert "models" in config
        assert "external_review" in config


    # --- OpenCode: no task files, no session ID ---

    def test_works_without_any_session_id(self, run_script, tmp_path):
        """OpenCode port: setup must succeed with no DEEP_SESSION_ID or task list env."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file), env_overrides={
            "DEEP_SESSION_ID": "",
            "CLAUDE_CODE_TASK_LIST_ID": "",
        })

        assert result.returncode == 0, result.stdout + result.stderr
        output = json.loads(result.stdout)
        assert output["success"] is True
        assert "tasks_written" not in output
        assert "task_list_id" not in output

    def test_does_not_write_claude_task_files(self, run_script, tmp_path):
        """OpenCode port: nothing is written under ~/.claude/tasks."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        assert not (tmp_path / ".claude").exists()

    def test_outputs_step_checklist(self, run_script, tmp_path):
        """Checklist replaces the Claude Code task list: done/current/pending per step."""
        (tmp_path / "claude-research.md").write_text("# Research")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        output = json.loads(result.stdout)
        steps = {s["step"]: s for s in output["checklist"]}
        assert [s["step"] for s in output["checklist"]] == list(range(6, 23))
        assert steps[6]["status"] == "done"
        assert steps[7]["status"] == "done"
        assert steps[8]["status"] == "current"
        assert steps[9]["status"] == "pending"
        assert steps[22]["status"] == "pending"
        assert steps[8]["reference"] == "interview-protocol.md"

    def test_checklist_all_done_when_complete(self, run_script, tmp_path):
        """Complete workflow marks every step done."""
        for name in ["claude-interview.md", "claude-spec.md", "claude-plan.md", "claude-plan-tdd.md"]:
            (tmp_path / name).write_text("# x")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        (sections_dir / "index.md").write_text(
            "<!-- SECTION_MANIFEST\nsection-01-setup\nEND_MANIFEST -->\n"
        )
        (sections_dir / "section-01-setup.md").write_text("# S1")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        output = json.loads(run_script(str(spec_file)).stdout)

        assert output["mode"] == "complete"
        assert all(s["status"] == "done" for s in output["checklist"])

    def test_includes_section_progress_when_index_exists(self, run_script, tmp_path):
        """Section progress and batches are reported so the agent can resume step 20."""
        for name in ["claude-interview.md", "claude-spec.md", "claude-plan.md", "claude-plan-tdd.md"]:
            (tmp_path / name).write_text("# x")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        manifest = "\n".join(f"section-{i:02d}-s{i}" for i in range(1, 10))
        (sections_dir / "index.md").write_text(
            f"<!-- SECTION_MANIFEST\n{manifest}\nEND_MANIFEST -->\n"
        )
        (sections_dir / "section-01-s1.md").write_text("# S1")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        output = json.loads(run_script(str(spec_file)).stdout)

        sections = output["sections"]
        assert sections["progress"] == "1/9"
        assert sections["total_batches"] == 2
        assert sections["next_batch"] == 1
        assert "section-02-s2" in sections["missing_sections"]

    def test_accepts_subagent_review_mode(self, run_script, tmp_path):
        """OpenCode review modes: external_llm, subagent, skip."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        output = json.loads(run_script(str(spec_file), extra_args=["--review-mode", "subagent"]).stdout)

        assert output["review_mode"] == "subagent"
        config = json.loads((tmp_path / "deep_plan_config.json").read_text())
        assert config["review_mode"] == "subagent"

    def test_rejects_opus_subagent_review_mode(self, run_script, tmp_path):
        """The Claude-only 'opus_subagent' mode does not exist in the OpenCode port."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file), extra_args=["--review-mode", "opus_subagent"])

        assert result.returncode == 2

    # --- Files found tests ---

    def test_includes_files_found(self, run_script, tmp_path):
        """Should include files_found summary in output."""
        (tmp_path / "claude-research.md").write_text("# Research")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert "files_found" in output
        assert "claude-research.md" in output["files_found"]

    # --- Message tests ---

    def test_message_for_new_session(self, run_script, tmp_path):
        """Should have appropriate message for new session."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert "new" in output["message"].lower()

    def test_message_for_resume_session(self, run_script, tmp_path):
        """Should have appropriate message for resume session."""
        (tmp_path / "claude-plan.md").write_text("# Plan")
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert "resum" in output["message"].lower()
        assert str(output["resume_from_step"]) in output["message"]

    # --- Path handling tests ---

    def test_relative_path_converted_to_absolute(self, run_script, tmp_path):
        """Should convert relative paths to absolute."""
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        # Note: This is tricky to test since we can't control cwd easily
        # Just verify output has absolute paths
        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        assert Path(output["planning_dir"]).is_absolute()
        assert Path(output["initial_file"]).is_absolute()

    # --- Missing prerequisite detection tests ---

    def test_missing_tdd_plan_when_index_exists(self, run_script, tmp_path):
        """Should detect missing claude-plan-tdd.md when sections/index.md exists.

        This catches the case where Claude skipped step 16 (TDD approach)
        but created the section index anyway.
        """
        # Create files that exist AFTER step 16, but NOT claude-plan-tdd.md
        (tmp_path / "claude-plan.md").write_text("# Plan")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        index_content = """<!-- SECTION_MANIFEST
section-01-setup
END_MANIFEST -->
# Index
"""
        (sections_dir / "index.md").write_text(index_content)
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 16 to create the missing TDD plan
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 16
        assert "MISSING PREREQUISITE" in output["message"]
        assert "claude-plan-tdd.md" in output["message"]
        assert "OVERWRITE" in output["message"]
        assert "sections/" in output["message"]

    def test_missing_tdd_plan_when_section_files_exist(self, run_script, tmp_path):
        """Should detect missing claude-plan-tdd.md when section files exist but no index."""
        (tmp_path / "claude-plan.md").write_text("# Plan")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        (sections_dir / "section-01-setup.md").write_text("# Section 1")
        # No index.md, no claude-plan-tdd.md
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 16 to create the missing TDD plan
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 16
        assert "MISSING PREREQUISITE" in output["message"]
        assert "OVERWRITE" in output["message"]

    def test_missing_plan_when_reviews_exist(self, run_script, tmp_path):
        """Should detect missing claude-plan.md when reviews exist."""
        reviews_dir = tmp_path / "reviews"
        reviews_dir.mkdir()
        (reviews_dir / "iteration-1-gemini.md").write_text("# Review")
        # No claude-plan.md
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 11 to create the missing plan
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 11
        assert "MISSING PREREQUISITE" in output["message"]
        assert "claude-plan.md" in output["message"]
        assert "OVERWRITE" in output["message"]
        assert "reviews/" in output["message"]

    def test_missing_spec_when_plan_exists(self, run_script, tmp_path):
        """Should detect missing claude-spec.md when plan exists."""
        (tmp_path / "claude-plan.md").write_text("# Plan")
        # No claude-spec.md
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 10 to create the missing spec
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 10
        assert "MISSING PREREQUISITE" in output["message"]
        assert "claude-spec.md" in output["message"]
        assert "OVERWRITE" in output["message"]
        assert "claude-plan.md" in output["message"]

    def test_missing_interview_when_spec_exists(self, run_script, tmp_path):
        """Should detect missing claude-interview.md when spec exists."""
        (tmp_path / "claude-spec.md").write_text("# Spec")
        # No claude-interview.md
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 9 to create the missing interview
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 9
        assert "MISSING PREREQUISITE" in output["message"]
        assert "claude-interview.md" in output["message"]
        assert "OVERWRITE" in output["message"]
        assert "claude-spec.md" in output["message"]

    def test_all_prerequisites_present(self, run_script, tmp_path):
        """Should resume normally when all prerequisites are present."""
        # Create all files in order
        (tmp_path / "claude-interview.md").write_text("# Interview")
        (tmp_path / "claude-spec.md").write_text("# Spec")
        (tmp_path / "claude-plan.md").write_text("# Plan")
        (tmp_path / "claude-plan-tdd.md").write_text("# TDD Plan")
        sections_dir = tmp_path / "sections"
        sections_dir.mkdir()
        index_content = """<!-- SECTION_MANIFEST
section-01-setup
END_MANIFEST -->
# Index
"""
        (sections_dir / "index.md").write_text(index_content)
        spec_file = tmp_path / "spec.md"
        spec_file.write_text("# Spec")

        result = run_script(str(spec_file))

        assert result.returncode == 0
        output = json.loads(result.stdout)

        # Should resume at step 19 (section writing) since all prereqs exist
        assert output["mode"] == "resume"
        assert output["resume_from_step"] == 19
        assert "MISSING PREREQUISITE" not in output["message"]
