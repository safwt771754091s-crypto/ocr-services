"""Scan every blob in git history for credential-shaped strings.

A file that was committed and then deleted is still readable by anyone with a
clone, so scanning the working tree or `HEAD` proves nothing. This walks every
blob reachable from any ref and reads it directly, which is the only way to see
a secret that was removed from the current tree.

Usage:
    python tools/scan_history_for_secrets.py            # report, exit 1 on a hit
    python tools/scan_history_for_secrets.py --quiet    # paths only
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass

# Each pattern is a credential shape, not a keyword. Matching the word
# "password" in prose or in a `.env.example` placeholder is noise; matching a
# scheme with a user and a secret in it is not.
PATTERNS: dict[str, re.Pattern[bytes]] = {
    "connection_url": re.compile(
        rb"(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|amqp)(?:\+\w+)?://"
        rb"[^\s:/'\"@]+:(?![A-Z]+@)"          # not `USER:PASSWORD@`, the doc shape
        rb"(?!(?:CHANGE_ME|PLACEHOLDER|EXAMPLE)[^@]*@)"
        rb"[^\s@'\"]+@[^\s'\"\s]+"
    ),
    # An assignment whose value is a literal, not a lookup or a call: the
    # right-hand side must not start with `os.`, `getenv`, a name that is
    # already a variable, or a placeholder.
    "assigned_secret": re.compile(
        # All-caps name required: `token = x` is a local variable, `API_TOKEN=x`
        # is configuration. Without this the rule fires on ordinary code.
        rb"^[ \t]*(?=[A-Z0-9_]*[A-Z])[A-Z0-9_]*(?:PASSWORD|SECRET|API_KEY|TOKEN|PRIVATE_KEY)[ \t]*="
        rb"[ \t]*(?![ \t]*$)"
        rb"(?![ \t]*[\"']?[ \t]*(?:os\.|getenv|environ|settings\.|self\.|request\.|"
        rb"config\.|\$\{|<))"
        rb"(?i:(?![\"']?[ \t]*(?:CHANGE[_-]?ME|PLACEHOLDER|EXAMPLE|YOUR_|XXX)))"
        rb"[\"']?[^\s\"']{8,}",
        re.MULTILINE,
    ),
    "aws_key": re.compile(rb"(?:AKIA|ASIA)[0-9A-Z]{16}"),
    "github_token": re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    "slack_token": re.compile(rb"xox[baprs]-[A-Za-z0-9\-]{10,}"),
    "jwt": re.compile(rb"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
}


@dataclass(frozen=True)
class Hit:
    path: str
    commit: str
    kind: str
    line: int
    in_head: bool = False

    def __str__(self) -> str:
        where = "IN HEAD" if self.in_head else "history only"
        return f"{self.path}  [{self.kind}]  line {self.line}  {where}  from {self.commit[:8]}"


def _run(*args: str) -> bytes:
    return subprocess.run(
        ["git", *args], capture_output=True, check=True, cwd=_repo_root()
    ).stdout


def _repo_root() -> str:
    return subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
    ).stdout.strip()


def blobs() -> list[tuple[str, str, str]]:
    """Every (blob_sha, path, commit) reachable from any ref, newest commit first.

    A blob reachable from several commits is listed once, with the commit that
    introduced it, because that is the commit a rewrite has to touch.
    """
    seen: dict[str, tuple[str, str]] = {}
    for commit in _run("rev-list", "--all").decode().split():
        listing = _run("ls-tree", "-r", "--format=%(objectname) %(path)", commit)
        for line in listing.decode("utf-8", "replace").splitlines():
            sha, _, path = line.partition(" ")
            seen.setdefault(sha, (path, commit))
    return [(sha, path, commit) for sha, (path, commit) in seen.items()]


# Test files contain sample credentials on purpose; flagging them teaches
# everyone to ignore the report.
_EXCLUDED = re.compile(r"(?:^|/)(?:tests?|test_[^/]*\.py$)")


def _head_blobs() -> dict[str, str]:
    """{path: blob_sha} for the current tree.

    Keyed by blob, not by path: a path that still exists may hold a fixed
    version, and reporting the old blob as "in HEAD" would claim a secret is
    live after it has been removed.
    """
    listing = _run("ls-tree", "-r", "--format=%(objectname) %(path)", "HEAD")
    blobs: dict[str, str] = {}
    for line in listing.decode("utf-8", "replace").splitlines():
        sha, _, path = line.partition(" ")
        blobs[path] = sha
    return blobs


def scan() -> list[Hit]:
    hits: list[Hit] = []
    in_head = _head_blobs()
    for sha, path, commit in blobs():
        data = _run("cat-file", "-p", sha)
        if b"\x00" in data[:8000]:  # binary: a key in an image is not our problem
            continue
        if _EXCLUDED.search(path):
            continue
        for kind, pattern in PATTERNS.items():
            match = pattern.search(data)
            if match is None:
                continue
            line = data[: match.start()].count(b"\n") + 1
            hits.append(
                Hit(
                    path=path,
                    commit=commit,
                    kind=kind,
                    line=line,
                    in_head=in_head.get(path) == sha,
                )
            )
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quiet", action="store_true", help="print paths only")
    args = parser.parse_args(argv)

    hits = scan()
    if not hits:
        print("no credential-shaped string in any reachable blob")
        return 0

    if args.quiet:
        for path in sorted({h.path for h in hits}):
            print(path)
    else:
        for hit in sorted(hits, key=lambda h: (not h.in_head, h.path, h.line)):
            print(hit)

    current = {h.path for h in hits if h.in_head}
    print(
        f"\n{len(hits)} hit(s) in {len({h.path for h in hits})} file(s); "
        f"{len(current)} file(s) still in HEAD",
        file=sys.stderr,
    )
    if current:
        print(f"present in HEAD: {', '.join(sorted(current))}", file=sys.stderr)
    print(
        "history-only hits need a history rewrite to remove; "
        "rotating the credential is the fix that always works",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
