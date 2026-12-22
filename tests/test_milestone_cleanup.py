import unittest
from email.message import Message
from urllib.error import HTTPError

from scripts.milestone_cleanup import ApiError, GitHub, cleanup


def event(*, merged=True, base="main", ref="milestones/v1.2.3", sha="abc"):
    repo = {"default_branch": "main", "owner": {"login": "o"}, "name": "r", "full_name": "o/r"}
    return {"repository": repo,
            "pull_request": {"merged": merged, "base": {"ref": base},
                             "head": {"ref": ref, "sha": sha,
                                      "repo": {"full_name": "o/r"}},
                             "base": {"ref": base, "repo": {"full_name": "o/r"}}}}


class FakeApi:
    def __init__(self, advanced=False, fail_issue=False):
        self.advanced = advanced
        self.fail_issue = fail_issue
        self.calls = []
        self.deleted = []

    def pages(self, path):
        if "/milestones?" in path:
            yield {"title": "v1.2.3", "number": 7}
        else:
            yield {"number": 1, "state": "open", "labels": [{"name": "in Milestone branch"}]}
            yield {"number": 2, "state": "closed", "labels": []}
            yield {"number": 9, "state": "open", "pull_request": {}, "labels": []}

    def request(self, method, path, data=None):
        self.calls.append((method, path, data))
        if method == "PATCH" and self.fail_issue:
            raise ApiError("injected failure")
        if method == "GET" and "/git/ref/heads/" in path:
            return {"object": {"sha": "new" if self.advanced else "abc"}}, {}
        return {}, {}

    def delete_branch(self, owner, name, ref, expected_sha):
        if self.advanced:
            raise ApiError("Branch advanced after merge")
        self.deleted.append((owner, name, ref, expected_sha))


class CleanupTests(unittest.TestCase):
    def test_closes_open_issue_removes_label_and_deletes_unchanged_branch(self):
        api = FakeApi()
        self.assertEqual(cleanup(event(), api), [])
        self.assertIn(("PATCH", "/repos/o/r/issues/1", {"state": "closed"}), api.calls)
        self.assertIn(("DELETE", "/repos/o/r/issues/1/labels/in%20Milestone%20branch", None), api.calls)
        self.assertEqual(api.deleted, [("o", "r", "milestones/v1.2.3", "abc")])

    def test_ignores_unmerged_unrelated_or_non_default_pr(self):
        for item in (event(merged=False), event(ref="feature/x"), event(base="dev")):
            api = FakeApi()
            self.assertEqual(cleanup(item, api), [])
            self.assertEqual(api.calls, [])

    def test_advanced_branch_is_not_deleted(self):
        api = FakeApi(advanced=True)
        self.assertTrue(any("advanced" in x for x in cleanup(event(), api)))
        self.assertFalse(api.deleted)

    def test_issue_failure_prevents_branch_deletion(self):
        api = FakeApi(fail_issue=True)
        self.assertTrue(cleanup(event(), api))
        self.assertFalse(api.deleted)

    def test_pagination_follows_next_link(self):
        class Response:
            def __init__(self, body, link=""):
                self.body, self.headers = body, {"Link": link}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return self.body
        links = []
        def opener(req, timeout):
            links.append(req.full_url)
            if len(links) == 1:
                return Response(b'[{"n":1}]', '<https://api.test/next?page=2>; rel="next"')
            return Response(b'[{"n":2}]')
        api = GitHub("https://api.test", "token", opener=opener, sleep=lambda _: None)
        self.assertEqual(list(api.pages("/items")), [{"n": 1}, {"n": 2}])
        self.assertEqual(links, ["https://api.test/items", "https://api.test/next?page=2"])

    def test_transient_http_error_retries(self):
        count = []
        class Response:
            headers = {}
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self): return b'{"ok":true}'
        def opener(req, timeout):
            count.append(1)
            if len(count) == 1:
                raise HTTPError(req.full_url, 503, "down", Message(), None)
            return Response()
        api = GitHub("https://api.test", "token", opener=opener, sleep=lambda _: None)
        self.assertEqual(api.request("GET", "/x")[0], {"ok": True})
        self.assertEqual(len(count), 2)

    def test_fork_head_is_rejected(self):
        item = event()
        item["pull_request"]["head"]["repo"]["full_name"] = "someone/r"
        api = FakeApi()
        self.assertTrue(cleanup(item, api))
        self.assertFalse(api.calls)

    def test_already_deleted_branch_is_safe_retry(self):
        class MissingApi(GitHub):
            def request(self, method, path, data=None):
                raise ApiError("GET ref failed with HTTP 404")
        api = MissingApi("https://api.test", "token")
        api.delete_branch("o", "r", "milestones/v1.2.3", "abc")


if __name__ == "__main__":
    unittest.main()
