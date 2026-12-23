"""Delete an unchanged, merged non-milestone PR branch in this repository."""
from __future__ import annotations

import json
import os
import sys

from milestone_cleanup import ApiError, GitHub


def cleanup(event, api):
    pr = event.get("pull_request", {})
    repo = event.get("repository", {})
    head = pr.get("head", {})
    ref = head.get("ref", "")
    if (pr.get("merged") is not True or not ref or ref.startswith("milestones/")
            or ref == repo.get("default_branch")):
        return
    owner = repo.get("owner", {}).get("login")
    name = repo.get("name")
    sha = head.get("sha")
    head_repo = (head.get("repo") or {}).get("full_name", "")
    if not owner or not name or not sha:
        raise ApiError("Event is missing repository owner, name or PR head SHA")
    if head_repo.lower() != f"{owner}/{name}".lower():
        return  # Fork branches belong to another repository.
    api.delete_branch(owner, name, ref, sha)


def main():
    try:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
            event = json.load(file)
        api = GitHub(os.environ["GITHUB_API_URL"], os.environ["GH_TOKEN"],
                     server_url=os.environ.get("GITHUB_SERVER_URL", "https://github.com"))
        cleanup(event, api)
    except (KeyError, OSError, json.JSONDecodeError, ApiError) as exc:
        print(f"PR branch cleanup failed: {exc}", file=sys.stderr)
        return 1
    print("PR branch cleanup completed or was not applicable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
