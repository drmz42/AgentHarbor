"""Positive Windows support matrix. Never used in place of Linux discovery."""
import os
from pathlib import Path
import sys
import unittest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

# Whole modules for portable contracts, named tests for mixed Linux/Windows files.
MODULES = [
    'test_acceptance', 'test_board_routing', 'test_brief', 'test_context_benchmark',
    'test_job_fingerprint', 'test_mcp_server', 'test_paired_context', 'test_public_baseline',
    'test_release_upgrade_report', 'test_review_freshness', 'test_task_show',
    'test_upgrade_binding', 'test_usage_recovery', 'test_windows_pilot', 'test_workflow',
]
CASES = {
    'test_agentharbor.HarborTests': [
        'init_refuses_existing_files_without_overwrite', 'existing_agent_contract_is_preserved',
        'task_lifecycle_and_event_history', 'concurrent_writes_do_not_lose_tasks',
        'only_one_concurrent_claim_succeeds', 'path_escape_and_symlink_refused',
        'unknown_schema_refused', 'documentation_budgets_and_links',
        'missing_skill_is_not_silently_ignored', 'worktree_source_and_lock'],
    'test_work_cycle.WorkCycleTests': [
        'intent_is_stored_without_schema_change', 'task_without_intent_stays_compatible',
        'review_requires_recorded_owner_and_gates_done_when_configured',
        'evidence_level_gates_completion_and_preserves_legacy_reviews',
        'review_search_is_literal_time_filtered_and_project_local',
        'dependencies_block_claim_until_done', 'release_returns_claim_to_queue_for_owner_only',
        'bounded_text_is_enforced', 'invalid_configuration_does_not_bypass_done_review'],
    'test_install.InstallerTests': [
        'modules_cover_every_local_import_of_installed_files',
        'existing_waste_component_remains_selected_after_update'],
    'test_installer_manifest.InstallerManifestTests': [
        'legacy_waste_survives_integrity_check_and_new_payload_selection',
        'legacy_exception_is_exact_even_with_valid_hashes',
        'source_payload_uses_posix_names_and_handles_crlf_versions',
        'unreviewed_files_or_missing_template_stop_payload_preparation',
        'windows_refusal_is_json_and_creates_no_prefix'],
    'test_plugin_package.PluginPackageTests': [
        'manifests_are_consistent', 'hooks_and_mcp_use_the_shim',
        'bundled_skills_match_templates', 'commands_have_frontmatter_and_reference_existing_tools'],
}


def main():
    if os.name != 'nt':
        raise SystemExit('For Linux, run python3 -B -m unittest discover -s tests -q')
    os.environ['PYTHONUTF8'] = '1'
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    names = MODULES + [cls + '.test_' + case for cls, cases in CASES.items() for case in cases]
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    expected = suite.countTestCases()
    result = unittest.TextTestRunner(verbosity=2 if '-v' in sys.argv else 1).run(suite)
    return int(not result.wasSuccessful() or result.skipped != [] or result.testsRun != expected or expected < len(names))


if __name__ == '__main__':
    raise SystemExit(main())
