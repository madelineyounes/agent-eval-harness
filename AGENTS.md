# Contributing to agent-eval-harness

- Make each change on a branch and merge through a pull request into `main`.
- Keep explanations in user-facing documentation. Keep code, tests, fixtures, configuration, and workflows free of comments.
- Develop behavior changes test-first. Confirm the new test fails for the expected reason, then implement the change and run it again.
- Give each PR a concise description with **What changed**, **Why**, and **How it was tested**. Name the commands or manual checks and their outcomes. For behavior changes, include the failing and passing results. State when a relevant check could not run.
- Start issue-backed work on a branch linked through the issue's Development section or `gh issue develop NUMBER --checkout`. Put `Closes #N` in the PR description for completed work, `Refs #N` for partial work, or `No issue:` followed by a reason for work without an issue. See the [issue tracking guide](docs/issue-tracking.md).
- Use the [build plan](docs/build-plan.md) for roadmap task order, file locations, and acceptance tests.
