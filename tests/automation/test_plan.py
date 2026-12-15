import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class PlanTest(unittest.TestCase):
    def test_nothing_depends_on_remote_runners(self):
        self.assertFalse((ROOT / '.github/workflows').exists())
        for task in json.loads((ROOT / 'docs/agent/tasks.json').read_text()):
            self.assertFalse([path for path in task['scope'] if path.startswith('.github')], task['id'])

    def test_queue_is_ordered_and_instructions_agree(self):
        self.assertEqual((ROOT / 'AGENTS.md').read_bytes(), (ROOT / 'CLAUDE.md').read_bytes())
        seen = set()
        milestones = set()
        for task in json.loads((ROOT / 'docs/agent/tasks.json').read_text()):
            self.assertNotIn(task['id'], seen)
            self.assertLessEqual(set(task['dependencies']), seen)
            self.assertIn(task['owner'], ('codex', 'claude'))
            self.assertTrue(task['acceptance'] and task['verify'] and task['scope'])
            self.assertTrue(set(task.get('environments', ())) <= {'python', 'npm'} and task.get('environments'))
            milestones.add(task['milestone'])
            seen.add(task['id'])
        self.assertEqual(milestones, {1, 2, 3, 4, 5})
