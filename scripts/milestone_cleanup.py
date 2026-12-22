"""Clean up issues and the branch after a merged milestone PR."""
from __future__ import annotations

import json
import os
import re
import base64
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

LABEL = "in Milestone branch"
RETRY_STATUSES = {429, 500, 502, 503, 504}


class ApiError(RuntimeError):
    pass


class GitHub:
    def __init__(self, base_url: str, token: str, *, server_url: str = "https://github.com",
                 opener=urllib.request.urlopen,
                 sleep=time.sleep, attempts: int = 4):
        self.base_url = base_url.rstrip("/")
        self.server_url = server_url.rstrip("/")
        self.token = token
        self.opener = opener
        self.sleep = sleep
        self.attempts = attempts

    def request(self, method: str, path: str, data: dict | None = None):
        url = path if path.startswith("https://") else self.base_url + path
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, method=method, headers={
            "Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
        })
        for attempt in range(self.attempts):
            try:
                with self.opener(req, timeout=30) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else None, dict(resp.headers)
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRY_STATUSES or attempt + 1 == self.attempts:
                    raise ApiError(f"{method} {url} failed with HTTP {exc.code}") from exc
                delay = min(2 ** attempt, 8)
                try:
                    delay = min(float(exc.headers.get("Retry-After", delay)), 30)
                except (TypeError, ValueError):
                    pass
                self.sleep(delay)
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt + 1 == self.attempts:
                    raise ApiError(f"{method} {url} failed after retries: {exc}") from exc
                self.sleep(min(2 ** attempt, 8))
        raise AssertionError("unreachable")

    def pages(self, path: str):
        url = self.base_url + path
        while url:
            data, headers = self.request("GET", url)
            if not isinstance(data, list):
                raise ApiError("Expected a list response while paging GitHub API")
            yield from data
            match = re.search(r'<([^>]+)>\s*;\s*rel="next"', headers.get("Link", ""))
            url = match.group(1) if match else None

    def delete_branch(self, owner: str, name: str, ref: str, expected_sha: str):
        path = f"/repos/{owner}/{name}/git/ref/heads/{urllib.parse.quote(ref, safe='/')}"
        try:
            current, _ = self.request("GET", path)
        except ApiError as exc:
            if "HTTP 404" in str(exc):
                return  # Idempotent retry after a prior successful deletion.
            raise
        if current.get("object", {}).get("sha") != expected_sha:
            raise ApiError(f"Branch {ref} advanced after merge; left it in place")
        # Git's lease makes the check and deletion atomic at the server. Keep the
        # credential in the subprocess environment, never in the command line.
        credential = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
        env = os.environ.copy()
        env.update({
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{self.server_url}/.extraheader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {credential}",
        })
        remote = f"{self.server_url}/{owner}/{name}.git"
        target = f"refs/heads/{ref}"
        result = subprocess.run(
            ["git", "push", f"--force-with-lease={target}:{expected_sha}", remote, f":{target}"],
            env=env, capture_output=True, text=True, timeout=60,
        )
        if result.returncode:
            raise ApiError(f"Atomic deletion of {ref} failed: {result.stderr.strip()}")


def cleanup(event: dict[str, Any], api: GitHub) -> list[str]:
    """Return recoverable failures; delete the branch only after all issue work succeeds."""
    pr = event.get("pull_request", {})
    repository = event.get("repository", {})
    default_branch = repository.get("default_branch")
    head = pr.get("head", {})
    base = pr.get("base", {})
    ref = head.get("ref", "")
    if (pr.get("merged") is not True or base.get("ref") != default_branch
            or not ref.startswith("milestones/") or not head.get("sha")):
        return []
    owner = repository.get("owner", {}).get("login")
    name = repository.get("name")
    if not owner or not name:
        return ["Event is missing repository owner or name"]
    head_repo = head.get("repo", {}).get("full_name")
    base_repo = base.get("repo", {}).get("full_name")
    if not head_repo or head_repo != base_repo or head_repo.lower() != f"{owner}/{name}".lower():
        return ["Milestone PR head must be a branch in the same repository"]
    version = ref.removeprefix("milestones/")
    if not version or "/" in version:
        return [f"Invalid milestone branch name: {ref}"]
    root = f"/repos/{owner}/{name}"
    failures: list[str] = []
    try:
        milestones = list(api.pages(root + "/milestones?state=all&per_page=100"))
        matches = [m for m in milestones if m.get("title") == version]
        if len(matches) != 1:
            return [f"Expected one milestone titled {version!r}; found {len(matches)}"]
        number = matches[0]["number"]
        issues = list(api.pages(f"{root}/issues?milestone={number}&state=all&per_page=100"))
        for issue in issues:
            if "pull_request" in issue:
                continue
            issue_url = root + f"/issues/{issue['number']}"
            if issue.get("state") != "closed":
                try:
                    api.request("PATCH", issue_url, {"state": "closed"})
                except ApiError as exc:
                    failures.append(f"Issue #{issue['number']} could not be closed: {exc}")
                    continue
            if any(label.get("name") == LABEL for label in issue.get("labels", [])):
                try:
                    api.request("DELETE", issue_url + "/labels/" + urllib.parse.quote(LABEL))
                except ApiError as exc:
                    failures.append(f"Label could not be removed from issue #{issue['number']}: {exc}")
        if failures:
            return failures
        api.delete_branch(owner, name, ref, head["sha"])
    except ApiError as exc:
        failures.append(str(exc))
    return failures


def main() -> int:
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
            event = json.load(f)
        failures = cleanup(event, GitHub(
            os.environ["GITHUB_API_URL"], os.environ["GH_TOKEN"],
            server_url=os.environ.get("GITHUB_SERVER_URL", "https://github.com")))
    except (KeyError, OSError, json.JSONDecodeError, ApiError) as exc:
        failures = [str(exc)]
    if failures:
        print("Milestone cleanup incomplete:", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        print("Retry by rerunning this workflow after resolving the API failure; closed issues and removed labels are safe to repeat. Delete the branch manually only after confirming its head still matches the merged PR.", file=sys.stderr)
        return 1
    print("Milestone cleanup completed or was not applicable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
