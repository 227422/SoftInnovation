"""Validate project documentation against the retained source baseline."""
import hashlib
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASELINE_SHA256 = '380f2c5fb333bb19ca90714ce48fde858fc3fe7155a22b52c0d681a07f9be985'


class ProjectDocsTests(unittest.TestCase):
    def test_original_product_document_is_preserved_byte_for_byte(self):
        original = ROOT / 'docs/archive/产品说明-2026-11-28.原版.md'
        self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), BASELINE_SHA256)


if __name__ == '__main__':
    unittest.main()
