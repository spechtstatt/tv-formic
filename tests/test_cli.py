import unittest

from tvformic.cli import _redact_log_line


class CLITests(unittest.TestCase):
    def test_log_redaction_removes_url_and_named_secret_values(self):
        line = ('GET https://user:pass@example.invalid/live?token=abc123 '
                'password=hunter2 authorization=BearerXYZ')
        cleaned = _redact_log_line(line)
        for secret in ('user:pass', 'abc123', 'hunter2', 'BearerXYZ'):
            self.assertNotIn(secret, cleaned)
        self.assertIn('<redacted>', cleaned)


if __name__ == '__main__':
    unittest.main()
