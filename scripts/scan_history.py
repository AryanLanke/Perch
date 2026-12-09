"""Scan the whole git history (every branch and tag) for tokens, keys and secret-looking files.

    python scripts\\scan_history.py            # prints hits with the secret itself hidden; exit 1 on a hit

Run before the repository goes public: publishing it also publishes every old commit. A hit is
printed as commit, file, pattern name and a redacted snippet. Review each one by hand: most are
test fixtures or placeholders, but one real token means the token must be revoked, not just deleted.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = {
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "any BEGIN block": r"-----BEGIN [A-Z ]+-----",
    "GitHub token": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}",
    "Google API key": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "Google OAuth client secret": r"\bGOCSPX-[0-9A-Za-z_\-]{20,}",
    "Google access token": r"\bya29\.[0-9A-Za-z_\-]{30,}",
    "Google refresh token": r"\b1//0[0-9A-Za-z_\-]{30,}",
    "refresh_token value": r"refresh_token[\"']?\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']",
    "client_secret value": r"client_secret[\"']?\s*[:=]\s*[\"'][^\"'\s]{12,}[\"']",
    "Google client id": r"\b\d{9,}-[0-9a-z]{20,}\.apps\.googleusercontent\.com",
    "Kaggle key": r"\bKGAT_[0-9a-f]{20,}|\"key\"\s*:\s*\"[0-9a-f]{32}\"",
    "Slack token": r"\bxox[abpr]-[0-9A-Za-z\-]{10,}",
    "OpenAI-style key": r"\bsk-[A-Za-z0-9]{32,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "Bearer token": r"[Bb]earer\s+[A-Za-z0-9._\-]{30,}",
    "password assignment": r"(?i)\b(?:password|passwd|app_password)\b[\"']?\s*[:=]\s*[\"'][^\"'\s]{6,}[\"']",
}
SECRET_FILES = re.compile(r"(^|/)(kaggle\.json|google-token\.json|google-client\.json|\.env|id_rsa|id_ed25519|"
                          r"[^/]+\.(pem|pfx|p12|key|bin|jks))$", re.I)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=True).stdout


def redact(text: str, match: re.Match) -> str:
    s = match.group(0)
    shown = s[:6] + "..." + f"({len(s)} chars)"
    line = text[max(0, match.start() - 30):match.start()].replace("\n", " ")
    return (line + shown)[-80:]


def main() -> int:
    hits: list[str] = []
    names = git("log", "--all", "--name-only", "--format=%x00%h").split("\x00")
    seen = set()
    for block in names:
        lines = block.strip().split("\n")
        if not lines or not lines[0]:
            continue
        commit = lines[0]
        for path in lines[1:]:
            if path and SECRET_FILES.search(path) and (path, commit) not in seen:
                seen.add((path, commit))
                hits.append(f"file     {commit}  {path}")
    log = git("log", "--all", "-p", "--no-color", "--format=%x00%h %s", "--diff-filter=AM", "-U0")
    compiled = {name: re.compile(rx) for name, rx in PATTERNS.items()}
    for chunk in log.split("\x00"):
        if not chunk.strip():
            continue
        header, _, body = chunk.partition("\n")
        commit = header.split(" ", 1)[0]
        current = ""
        for line in body.split("\n"):
            if line.startswith("+++ b/"):
                current = line[6:]
                continue
            if not line.startswith("+") or line.startswith("+++"):
                continue
            for name, rx in compiled.items():
                m = rx.search(line)
                if m:
                    hits.append(f"{name:26} {commit}  {current}  ...{redact(line, m)}")
    for h in sorted(set(hits)):
        print(h)
    print(f"\n{len(set(hits))} hit(s) in {len(git('rev-list', '--all').split())} commits")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
