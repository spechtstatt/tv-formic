# Contributing

## Issues and milestones

Before application or behavior-changing work, create or identify a GitHub issue and assign it to a version-named milestone such as `v0.5.2`. Documentation, assets, configuration, pipelines, and similar non-application changes may proceed without an issue. The effect matters: any change to application behavior needs an issue, regardless of file type. These requirements are a contributor convention, not automatically enforced.

Start a milestone from the default branch on `milestones/<version>`, for example `milestones/v0.5.2`. Immediately set `VERSION` to the version without `v` and add a matching `## v0.5.2` section below `Unreleased` in `CHANGELOG.md`, without inventing a release date. Commit those changes and open a draft milestone PR targeting the default branch. Issue branches and PRs may target the milestone branch. Add user-visible changes to the version section as work is completed; move existing Unreleased entries only when they belong to the milestone.

Once an issue's work is integrated and verified on the milestone branch, apply the exact label `in Milestone branch` and leave the issue open. Remove the label if work is reverted or deferred. Track completion in the milestone PR and use supported closing references where applicable; GitHub only interprets closing keywords for PRs targeting the default branch, and manually linked issue counts may be limited.

Before the milestone PR is merged, move deferred or unfinished issues to another milestone or remove their milestone assignment: the merge cleanup closes every issue still assigned to the milestone. The maintainer manually merges the milestone PR when ready. After a successful merge, the cleanup workflow closes assigned issues, removes the label and deletes the merged remote milestone branch only after cleanup succeeds and the branch has not advanced. It leaves local branches and worktrees alone. If cleanup fails, inspect the workflow log, correct the cause and rerun the failed workflow; closing issues and removing labels can be safely retried. If the branch has advanced, inspect it and delete it manually only when its work is preserved. If automation is unavailable, perform these steps manually after verifying the merge.

## Review and delivery

Use a dedicated branch and worktree when practical, keeping the primary checkout on the default branch. Preserve unrelated work. Review the diff, run checks appropriate to the change, commit only related changes, and report failures and limitations in the PR. Do not merge into the default branch without explicit authorization. Stable CI checks should be made required when suitable checks exist.

## Branch cleanup after merging

Keep GitHub's repository-wide automatic head-branch deletion disabled, so it cannot bypass milestone cleanup. After a non-milestone PR is merged, the PR branch cleanup workflow deletes its remote source branch if it belongs to this repository and has not advanced since the merge, including when the PR targets a milestone branch. Fork branches are left alone. If cleanup fails, inspect the workflow log and retry after resolving the cause; delete a branch manually only after confirming that its remaining work is preserved. The workflow leaves advanced branches in place for inspection. For a PR targeting a milestone branch, that branch must contain the workflow; otherwise follow the manual procedure after confirming the merge and preserving any later work.

Branches named `milestones/<version>` follow the milestone cleanup procedure above: the workflow deletes the remote branch only after issue cleanup succeeds and the branch has not advanced. Do not manually delete one before that cleanup; if cleanup fails or automation is unavailable, follow the recovery procedure above. Remote branch deletion does not remove local branches or worktrees; clean those up separately when they are no longer needed, preserving unmerged work.

## Releases

The manual release workflow is a disabled scaffold: packaging and publication have not been implemented. Before enabling publication, implement and verify project-specific tests and builds; configure and verify a protected environment with an explicit approval gate that permits the maintainer to approve their own release; and ensure the publishing identity can create protected release tags with suitably scoped access. Verify the default branch and exact tested commit, `VERSION` and matching changelog section, and absence of the tag and release both before and after approval. Publish complete artifacts through a draft release, never reuse or force-update a tag, and document recovery from partial failures. Starting setup does not publish a release.
