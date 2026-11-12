import concurrent.futures
from pathlib import Path
import tempfile
import unittest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agentharbor as ah


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_existing_contract_preserved_and_candidate_private(self):
        contract = self.root / 'AGENTS.md'
        contract.write_text('Owner contract\n')
        plan = ah.onboarding_plan(self.root)
        self.assertFalse((self.root / '.agentharbor').exists())
        result = ah.initialize(self.root, plan['review'])
        self.assertTrue(result['manual_review_required'])
        self.assertEqual(contract.read_text(), 'Owner contract\n')
        self.assertEqual((self.root / '.agentharbor/template-candidates/AGENTS.md').read_bytes(),
                         (ah.SOURCE / 'templates/AGENTS.md').read_bytes())
        self.assertTrue(ah.documentation(self.root)['ok'])
        with self.assertRaises(ValueError):
            ah.onboarding_plan(self.root)

    def test_economy_guidance_is_offered_without_overwriting_owner_contract(self):
        contract = self.root / 'AGENTS.md'
        contract.write_text('Owner instructions\n')
        plan = ah.onboarding_plan(self.root)
        ah.initialize(self.root, plan['review'])
        candidate = self.root / '.agentharbor/template-candidates/AGENTS.md'
        self.assertIn('Batch independent reads', candidate.read_text())
        self.assertEqual(contract.read_text(), 'Owner instructions\n')
        fresh = self.root / 'fresh'
        fresh.mkdir()
        ah.initialize(fresh)
        self.assertEqual((fresh / 'AGENTS.md').read_bytes(), candidate.read_bytes())

    def test_stale_review_leaves_project_without_state(self):
        plan = ah.onboarding_plan(self.root)
        (self.root / 'AGENTS.md').write_text('New contract')
        with self.assertRaises(ValueError):
            ah.initialize(self.root, plan['review'])
        self.assertFalse((self.root / '.agentharbor').exists())

    def test_conflicting_skill_preserved_and_problems_reported(self):
        relative = '.agents/skills/agentharbor-tasks/SKILL.md'
        skill = self.root / relative
        skill.parent.mkdir(parents=True)
        skill.write_text('Owner skill')
        plan = ah.onboarding_plan(self.root)
        ah.initialize(self.root, plan['review'])
        self.assertEqual(skill.read_text(), 'Owner skill')
        self.assertTrue((self.root / '.agentharbor/template-candidates' / relative).is_file())
        self.assertFalse(ah.documentation(self.root)['ok'])

    def test_symlink_and_oversized_collision_refused(self):
        contract = self.root / 'AGENTS.md'
        contract.symlink_to(ah.SOURCE / 'templates/AGENTS.md')
        with self.assertRaises(ValueError):
            ah.onboarding_plan(self.root)
        contract.unlink()
        contract.write_bytes(b'x' * (2 * 1024 * 1024 + 1))
        with self.assertRaises(ValueError):
            ah.onboarding_plan(self.root)
        self.assertFalse((self.root / '.agentharbor').exists())

    def test_review_bound_to_project_and_templates(self):
        plan = ah.onboarding_plan(self.root)
        other = self.root / 'other'
        other.mkdir()
        with self.assertRaises(ValueError):
            ah.initialize(other, plan['review'])
        self.assertFalse((other / '.agentharbor').exists())

    def test_parallel_apply_cannot_reset_tasks(self):
        plan = ah.onboarding_plan(self.root)
        def apply(_):
            try:
                ah.initialize(self.root, plan['review'])
                return True
            except (ValueError, OSError):
                return False
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(apply, range(2)))
        self.assertEqual(sorted(results), [False, True])
        with self.assertRaises(ValueError):
            ah.initialize(self.root, plan['review'])
