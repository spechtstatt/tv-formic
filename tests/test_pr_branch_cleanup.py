import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from pr_branch_cleanup import cleanup
from milestone_cleanup import ApiError


def event(ref="feature/test", merged=True, sha="abc", head_repo="o/r", base="main"):
    return {"repository": {"default_branch": "main", "owner": {"login": "o"}, "name": "r"},
            "pull_request": {"merged": merged, "base": {"ref": base},
                             "head": {"ref": ref, "sha": sha,
                                      "repo": {"full_name": head_repo}}}}


class FakeApi:
    def __init__(self):
        self.deleted = []

    def delete_branch(self, owner, name, ref, sha):
        self.deleted.append((owner, name, ref, sha))


class CleanupTests(unittest.TestCase):
    def test_merged_branch_deleted_with_merged_sha_lease(self):
        for base in ("main", "milestones/v1.0.0"):
            api = FakeApi()
            cleanup(event(base=base), api)
            self.assertEqual(api.deleted, [("o", "r", "feature/test", "abc")])

    def test_unmerged_milestone_default_and_fork_are_left_alone(self):
        for item in (event(merged=False), event(ref="milestones/v1.0.0"),
                     event(ref="main"), event(head_repo="other/r")):
            api = FakeApi()
            cleanup(item, api)
            self.assertEqual(api.deleted, [])

    def test_missing_sha_fails_without_deleting(self):
        api = FakeApi()
        with self.assertRaises(ApiError):
            cleanup(event(sha=""), api)
        self.assertEqual(api.deleted, [])

    def test_delete_failure_propagates(self):
        class AdvancedApi(FakeApi):
            def delete_branch(self, *args):
                raise ApiError("branch advanced")
        with self.assertRaisesRegex(ApiError, "advanced"):
            cleanup(event(), AdvancedApi())


if __name__ == "__main__":
    unittest.main()
