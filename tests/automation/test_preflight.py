"""Preflight against stand-in CLIs, so each refusal is exercised without an account."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import SOURCE
import sandbox

CODEX = """#!/bin/sh
case "$1 $2" in
  "exec --help") echo "--ephemeral --ignore-user-config --config --output-schema --json" ;;
  "login status") echo "Logged in using ChatGPT" ;;
  "sandbox "*) for last; do :; done; test "$last" = /usr/bin ;;
  *) echo "codex-cli 0" ;;
esac
"""
CLAUDE = """#!/bin/sh
case "$1 $2" in
  "--help ") echo "--restricted --strict-mcp-config --permission-mode --json-schema --tools" ;;
  "auth status") echo '{"loggedIn": true, "authMethod": "claude.ai", "apiProvider": "firstParty"}' ;;
  *) echo "claude 0" ;;
esac
"""


class PreflightTest(unittest.TestCase):
    def check(self, codex=CODEX, claude=CLAUDE):
        with tempfile.TemporaryDirectory() as temp:
            for name, text in (('codex', codex), ('claude', claude)):
                path = Path(temp) / name
                path.write_text(text)
                path.chmod(0o755)
            result = subprocess.run([sys.executable, str(SOURCE / 'automation/preflight.py')], capture_output=True, text=True,
                                    env={**os.environ, 'PATH': temp + os.pathsep + os.environ['PATH']})
        return result.returncode, result.stdout + result.stderr

    def refused(self, reason, **clis):
        status, output = self.check(**clis)
        self.assertNotEqual(status, 0)
        self.assertIn(reason, output)

    def change(self, text, old, new):
        self.assertIn(old, text)
        return text.replace(old, new)

    def test_supported_clis_pass(self):
        status, output = self.check()
        self.assertEqual(status, 0, output)

    def test_provider_keys_are_not_passed_on(self):
        keys = 'test -z "$ANTHROPIC_API_KEY$OPENAI_API_KEY$ANTHROPIC_BASE_URL" || exit 9\ncase'
        with mock.patch.dict(os.environ, ANTHROPIC_API_KEY='dummy', OPENAI_API_KEY='dummy', ANTHROPIC_BASE_URL='http://x'):
            status, output = self.check(codex=self.change(CODEX, 'case', keys), claude=self.change(CLAUDE, 'case', keys))
        self.assertEqual(status, 0, output)

    def test_missing_flags_are_refused(self):
        self.refused('codex CLI interface', codex=self.change(CODEX, '--ignore-user-config ', ''))
        self.refused('claude CLI interface', claude=self.change(CLAUDE, '--restricted ', ''))

    def test_api_billed_logins_are_refused(self):
        self.refused('ChatGPT login', codex=self.change(CODEX, 'using ChatGPT', 'using an API key'))
        self.refused('subscription login', claude=self.change(CLAUDE, 'claude.ai', 'apiKey'))
        self.refused('subscription login', claude=self.change(CLAUDE, 'firstParty', 'bedrock'))
        self.refused('subscription login', claude=self.change(CLAUDE, 'true', 'false'))
        self.refused('subscription login', claude=self.change(CLAUDE, "echo '{", "exit 1; echo '{"))

    @unittest.skipUnless(sandbox.supported(), 'macOS sandbox')
    def test_codex_must_confine_reads(self):
        for result in ('true', 'false'):  # reads everything, reads nothing
            self.refused('read profile', codex=self.change(CODEX, 'test "$last" = /usr/bin', result))
