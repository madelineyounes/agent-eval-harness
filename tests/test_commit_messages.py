import unittest

from scripts.check_commit_messages import problems


class CommitMessageTests(unittest.TestCase):
    def test_accepts_repository_subject_style_and_a_separated_body(self):
        self.assertEqual(problems("Add coverage to eval checks\n\nInclude CLI subprocesses.\n"), [])

    def test_rejects_temporary_subjects_and_unseparated_bodies(self):
        self.assertIn("squash fixup commits before merging", problems("fixup! Add coverage\n"))
        self.assertIn("separate the subject and body with a blank line", problems("Add coverage\nMissing blank line\n"))

    def test_rejects_missing_or_overlong_subjects(self):
        self.assertTrue(problems("\n"))
        self.assertTrue(problems("x" * 101))
