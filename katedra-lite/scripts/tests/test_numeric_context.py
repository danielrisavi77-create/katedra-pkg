"""Contract shared with the Katedra passage review queue."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from numeric_context import numeric_reasons
from passage_audit import audit_passage


class NumericContext(unittest.TestCase):
    def test_examples(self):
        for row in json.loads(Path(__file__).with_name('numeric-context.json').read_text(encoding='utf-8')):
            with self.subTest(claim=row['claim'], excerpt=row['excerpt']):
                self.assertEqual(numeric_reasons(row['claim'], row['excerpt']), row['reasons'])

    def test_anchored_but_wrong_measurement(self):
        result = audit_passage('Udio je pao za 5 % (Horvat, 2019: PDF 1).',
                               {'authors': 'Horvat, Ivan', 'year': '2019'},
                               {'pages': ['Udio je porastao za 5 %.']})
        self.assertIn('comparison_direction_mismatch', result['reasons'])
        self.assertEqual(result['status'], 'review')
        self.assertFalse(result['semantic_verified'])


if __name__ == '__main__':
    unittest.main()
