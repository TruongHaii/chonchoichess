import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PlanTest(unittest.TestCase):
    def test_queue_is_ordered_and_instructions_agree(self):
        self.assertEqual((ROOT / 'AGENTS.md').read_bytes(), (ROOT / 'CLAUDE.md').read_bytes())
        seen = set()
        milestones = set()
        for task in json.loads((ROOT / 'docs/agent/tasks.json').read_text()):
            self.assertNotIn(task['id'], seen)
            self.assertLessEqual(set(task['dependencies']), seen)
            self.assertIn(task['owner'], ('codex', 'claude'))
            self.assertTrue(task['acceptance'] and task['verify'] and task['scope'])
            milestones.add(task['milestone'])
            seen.add(task['id'])
        self.assertEqual(milestones, {1, 2, 3, 4})
