"""Prevent regressions to browser-native action dialogs in shipped frontend."""
import re
from pathlib import Path
import unittest

STATIC = Path(__file__).resolve().parents[1] / 'app' / 'static'

class DecisionDialogTests(unittest.TestCase):
    def test_no_native_action_dialogs(self):
        for path in STATIC.rglob('*'):
            if path.suffix in {'.js', '.html'}:
                with self.subTest(file=path.name):
                    self.assertIsNone(re.search(r'\b(?:confirm|prompt|alert)\s*\(', path.read_text(encoding='utf-8')))
    def test_beforeunload_protection_retained(self):
        js = (STATIC / 'ui.js').read_text(encoding='utf-8')
        self.assertIn("window.addEventListener('beforeunload'", js)
        self.assertIn("e.returnValue=''", js)
