from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class GitPublisherError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass(frozen=True)
class GitPublishResult:
    changed: bool
    pushed: bool
    commit_sha: str


class GitRunner(Protocol):
    def __call__(self, args: list[str], *, cwd: Path) -> CommandResult:
        ...


def subprocess_git_runner(args: list[str], *, cwd: Path) -> CommandResult:
    result = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True)
    return CommandResult(result.returncode, result.stdout, result.stderr)


class GitHubPublisher:
    def __init__(self, repo_path: str | Path, *, runner: GitRunner | None = None) -> None:
        self.repo_path = Path(repo_path)
        self.runner = runner or subprocess_git_runner

    def prepare(self) -> None:
        self._ensure_clean()
        self._run(["pull", "--ff-only", "origin", "main"])

    def commit_dist_and_push(self, commit_message: str) -> GitPublishResult:
        self._run(["add", "dist"])
        if self._run(["diff", "--cached", "--quiet"], check=False).returncode == 0:
            return GitPublishResult(changed=False, pushed=False, commit_sha=self.head_sha())
        self._run(["commit", "-m", commit_message])
        commit_sha = self.head_sha()
        self._run(["push", "origin", "main"])
        return GitPublishResult(changed=True, pushed=True, commit_sha=commit_sha)

    def push_main(self) -> None:
        self._run(["push", "origin", "main"])

    def head_sha(self) -> str:
        return self._run(["rev-parse", "HEAD"]).stdout.strip()

    def _ensure_clean(self) -> None:
        status = self._run(["status", "--porcelain"]).stdout.strip()
        if status:
            raise GitPublisherError(f"Vexulor site repo has uncommitted changes:\n{status}")

    def _run(self, args: list[str], *, check: bool = True) -> CommandResult:
        result = self.runner(args, cwd=self.repo_path)
        if check and result.returncode != 0:
            detail = (result.stderr or result.stdout or "git command failed").strip()
            raise GitPublisherError(f"git {' '.join(args)} failed: {detail}")
        return result
