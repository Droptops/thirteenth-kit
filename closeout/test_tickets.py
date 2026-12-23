import hashlib
import re
import subprocess
import sys
import unittest
from closeout import tickets


class TicketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = tickets.SOURCE.read_bytes()
        cls.output = tickets.render(cls.data)

    def test_exact_ids_once_in_order(self):
        ids = re.findall(r'<span>((?:K|[123])-\d{3})</span>', self.output)
        expected = [f'{p}-{n:03d}' for p, count in zip(('K', '1', '2', '3'), (52, 42, 63, 69)) for n in range(1, count + 1)]
        self.assertEqual(ids, expected)
        self.assertEqual(self.output.count('class="page"'), 4)
        self.assertEqual(self.output.count('class="box"'), 226)

    def test_recipe_and_provenance(self):
        self.assertEqual(self.output.count('six-item recipe'), 4)
        self.assertEqual(self.output.count('<li>'), 24)
        self.assertIn(hashlib.sha256(self.data).hexdigest()[:12], self.output)
        self.assertIn('consecutive checked ID ranges', self.output)
        self.assertIn('https://droptops.github.io/thirteenth-kit/closeout/', self.output)
        self.assertNotRegex(self.output, r'<(?:script|link|img)\b')
        self.assertEqual(tickets.render(self.data), self.output)

    def test_tampering_fails_closed(self):
        for changed in (self.data.replace(b'156', b'157', 1), self.data + b'\n', b''):
            with self.assertRaises(ValueError):
                tickets.render(changed)

    def test_cli(self):
        result = subprocess.run([sys.executable, '-B', str(tickets.SOURCE.parent.parent / 'closeout' / 'tickets.py')], capture_output=True, check=True)
        self.assertEqual(result.stdout, self.output.encode('utf-8'))


if __name__ == '__main__':
    unittest.main()
