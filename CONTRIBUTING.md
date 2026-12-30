# Contributing to MeetingScribe

Use one repository with short-lived feature branches and pull requests into `main`. A worktree gives each active task its own checkout while sharing the repository's commit history. Do not use chat forks alone as filesystem isolation.

## Branches and review access

`main` is the integration branch. Start from current `origin/main` and use a short-lived `feature/`, `fix/`, or `chore/` branch. Inspect existing worktrees before creating one; never reset or remove someone else's work.

Read [current status](docs/CURRENT-STATUS.md) and the [reviewer guide](docs/REVIEWER-GUIDE.md). Contributions follow the project’s [MIT + No Claude (see LICENSE.txt)](LICENSE.txt) license.

Create release tags only for reviewed artifacts. Public pushes, merges, installer distribution and repository visibility changes need the owner's authorization; a local documentation review does not authorize them.

## Working on a change

1. Use the correct worktree; inspect `git status` before editing.
2. Keep changes limited to that branch's scope. UI work should not alter capture/transcription behavior without explicit coordination.
3. Run relevant tests and `python tools/check_repository.py`. Never record a real microphone as an automated test.
4. Review `git diff` and staged paths, then commit a descriptive message and push the feature branch.
5. Open a draft pull request early. Describe the user-visible result and test evidence; mark it ready only when reviewable.
6. Merge by squash after checks and review. UI changes also need the user's visual acceptance. Resolve conflicts by preserving the intended behavior from both branches, then rerun affected checks.
7. Delete the remote feature branch after merge if no longer needed. Remove a local worktree only after checking it is clean; never force-remove another task's work.

## Common commands

From the repository root, list current checkouts:

```powershell
git worktree list
git status --short --branch
git branch -vv
```

For a later task, after fetching the reviewed main branch:

```powershell
git fetch origin
git worktree add -b feature/example ../worktrees/example origin/main
```

Use normal pushes; do not force-push shared branches. Do not merge directly into `main` merely because an agent has finished. GitHub branch-protection enforcement depends on account capabilities; if unavailable, the PR workflow still applies, but do not describe the branch as protected.

## Tests and builds

For a version change, update `version.py`, `CHANGELOG.md`, and the relevant validation document. The payload helper generates NSIS version definitions from `version.py`; never hand-edit an installed version label. Record the source commit, executable and installer SHA-256, checks run, and remaining limits in the release report. Keep reports free of meeting content and personal paths.

Before starting work, inspect the worktree and configured remotes. Fetch the latest `main` and resolve any divergence deliberately.

Fast tests use `requirements-test.txt`. The Windows release workflow also runs the synthetic suite before compiling the installer. `installed-versions.txt` records a historical environment. Use [TESTING.md](docs/TESTING.md) and the [installer build guide](packaging/BUILD.md) for current instructions.

Keep model weights and environments local to a worktree or in an explicitly configured external cache. Do not copy a virtual environment into Git. Use the Windows build helper to stage packaging outside the source tree.

## Reports and secrets

Use synthetic fixtures. Describe audio-routing and failures without uploading real recordings, transcript text, user file paths or credentials. The lightweight repository checker catches common accidental files and token formats; it is not a complete secret scanner or security audit.
