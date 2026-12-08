# Track roadmap work in GitHub Issues

The `Sync roadmap issues` workflow creates two parent issues and their sub-issues when the roadmap first lands on `main`. Edit `.github/roadmap.json` through a PR to add planned work. The workflow also accepts a manual run from `main`.

Keep each issue's Roadmap ID in its description. The workflow uses that ID to find existing open and closed issues. You can edit issue titles, descriptions, and status on GitHub.

## Start and finish issue work

Create the branch from the issue's **Development** section or run `gh issue develop 42 --checkout` from the repository. To associate a branch you already created, link it from the issue's **Development** section. [GitHub linked branches](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/creating-a-branch-for-an-issue) · [GitHub CLI](https://cli.github.com/manual/gh_issue_develop)

Use a standalone line in the PR description for each issue.

- Write `Closes #42` when the PR completes the issue. GitHub closes the issue and updates its parent's progress when the PR merges into the default branch.
- Write `Refs #42` when the PR only completes part of the issue.
- Write `No issue: Refresh CI dependencies.` for a PR without an issue. Give the reason for that PR.

For an issue in another repository, qualify the reference, for example `Closes madelineyounes/agent-eval-harness#42`. PR checks validate the description after it changes, and auto-merge checks the current description again before merging. [GitHub PR closing keywords](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)

For profile pins, résumé edits, and other work that happens outside a PR, close the issue on GitHub once the result is verified.
