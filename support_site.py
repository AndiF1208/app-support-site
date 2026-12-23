#!/usr/bin/env python3
"""Create a support page and privacy policy for a mobile app, hosted free on GitHub Pages.

Renders templates/README.md (support page) and templates/privacy.md (privacy policy),
pushes them to a public repository named <slug>-support and enables GitHub Pages.
Every step is idempotent: re-running updates the pages in place.

Usage:
    python3 support_site.py <slug> "<App Name>" --email "<support email>" --publisher "Example Apps"
    python3 support_site.py <slug> "<App Name>" --email ... --publisher ... --out ./preview   # render only

Token: GITHUB_TOKEN environment variable, else `gh auth token` (GitHub CLI).
"""

import argparse
import base64
import hashlib
import json
import os
import re
import string
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

API = "https://api.github.com"
TEMPLATES = Path(__file__).resolve().parent / "templates"
PAGES = ("README.md", "privacy.md")
SLUG = re.compile(r"[A-Za-z0-9._-]{1,92}")  # GitHub repo names allow 100 chars; "-support" takes 8


def render(template_dir: Path, values: dict) -> dict:
    """Return {filename: text} for every page; a missing placeholder value raises KeyError."""
    return {name: string.Template((template_dir / name).read_text(encoding="utf-8")).substitute(values)
            for name in PAGES}


def token() -> str:
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if not tok:
        try:
            tok = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"],
                                 capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            tok = ""
    if not tok:
        raise SystemExit("No GitHub token: set GITHUB_TOKEN or log in with `gh auth login`.")
    if not re.fullmatch(r"[\x21-\x7e]+", tok):
        raise SystemExit("GitHub token contains invalid characters (whitespace or non-ASCII).")
    return tok


def blob_sha(data: bytes) -> str:
    """Git blob SHA-1, as the Contents API reports it for a file."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Surface 3xx as HTTPError instead of silently following it."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


class GitHub:
    def __init__(self, tok: str):
        self.token = tok
        self.headers = {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def call(self, method: str, path: str, body=None):
        """Return (status, parsed JSON or raw text). HTTP errors and redirects are returned, not raised."""
        data = json.dumps(body).encode() if body is not None else None
        headers = dict(self.headers)
        if method == "GET" and "/contents/" in path:
            headers["Accept"] = "application/vnd.github.object+json"  # sha even for files over 1 MB
        req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
        try:
            with OPENER.open(req, timeout=30) as r:
                status, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read()
        try:
            return status, (json.loads(raw) if raw else None)
        except ValueError:  # e.g. an HTML error page from a proxy
            return status, raw.decode("utf-8", "replace")

    def must(self, method: str, path: str, body=None):
        """Return the response body; only 200 and 201 (the documented successes of every call here) pass."""
        status, out = self.call(method, path, body)
        if status not in (200, 201):
            self.fail(method, path, status, out)
        return out

    def fail(self, method: str, path: str, status: int, out):
        """Stop with the HTTP status; the token is redacted before truncation in case a proxy echoes it."""
        detail = str(out)
        tok = getattr(self, "token", "")
        if tok:
            detail = detail.replace(tok, "[redacted]")
        raise SystemExit(f"{method} {path} failed: HTTP {status} {detail[:300]}")


def ensure_repo(gh: GitHub, owner: str, repo: str, app_name: str, homepage: str) -> dict:
    """Return the repository, creating it public if missing; refuse an existing private one."""
    status, out = gh.call("GET", f"/repos/{owner}/{repo}")
    if status == 200:
        if out.get("private"):
            raise SystemExit(f"{owner}/{repo} exists and is private; make it public or choose another slug.")
        print(f"  repo {owner}/{repo} exists")
        return out
    if status != 404:
        gh.fail("GET", f"/repos/{owner}/{repo}", status, out)
    out = gh.must("POST", "/user/repos", {
        "name": repo,
        "description": f"Support and privacy policy for {app_name}",
        "homepage": homepage,
        "private": False,
        "auto_init": True,  # initial commit, so the Contents API has a branch to write to
    })
    print(f"  created repo {owner}/{repo}")
    return out


def check_pages(gh: GitHub, owner: str, repo: str, branch: str):
    """Return the existing Pages site, or None if there is none; refuse a site served from elsewhere."""
    status, out = gh.call("GET", f"/repos/{owner}/{repo}/pages")
    if status == 404:
        return None
    if status != 200:
        gh.fail("GET", f"/repos/{owner}/{repo}/pages", status, out)
    source = out.get("source") or {}
    if out.get("build_type") == "workflow" or source.get("branch") != branch or source.get("path") != "/":
        raise SystemExit(f"GitHub Pages of {owner}/{repo} is not served from the root of '{branch}'; "
                         "change its source in the repository's Pages settings first.")
    return out


def check_root(gh: GitHub, owner: str, repo: str, branch: str) -> None:
    """Refuse files that would stop README.md becoming the home page or privacy.md becoming privacy.html."""
    ref = urllib.parse.urlencode({"ref": branch})
    for name in ("index.html", "index.htm", "index.md", "index.markdown", "privacy.html", "privacy.markdown", ".nojekyll"):
        status, out = gh.call("GET", f"/repos/{owner}/{repo}/contents/{name}?{ref}")
        if status == 200:
            raise SystemExit(f"{owner}/{repo} has {name} in its root, which conflicts with the generated pages; "
                             "remove it first.")
        if status != 404:
            gh.fail("GET", f"contents/{name}", status, out)


def put_file(gh: GitHub, owner: str, repo: str, branch: str, path: str, text: str) -> None:
    """Create or replace one file through the Contents API; unchanged content makes no commit."""
    ref = urllib.parse.urlencode({"ref": branch})
    status, cur = gh.call("GET", f"/repos/{owner}/{repo}/contents/{path}?{ref}")
    if status not in (200, 404):
        gh.fail("GET", f"contents/{path}", status, cur)
    data = text.encode("utf-8")
    sha = cur.get("sha") if status == 200 and isinstance(cur, dict) else None
    if sha == blob_sha(data):
        print(f"  {path} unchanged")
        return
    body = {"message": f"Update {path}", "content": base64.b64encode(data).decode(), "branch": branch}
    if sha:
        body["sha"] = sha
    gh.must("PUT", f"/repos/{owner}/{repo}/contents/{path}", body)
    print(f"  {'updated' if sha else 'added'} {path}")


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # never abort on a console that lacks a glyph
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("slug", help="short app id (letters, digits, . _ -); the repository becomes <slug>-support")
    p.add_argument("app_name", help='display name, e.g. "Aura Moment"')
    p.add_argument("--email", required=True, help="support and privacy contact address")
    p.add_argument("--publisher", required=True, help="copyright holder shown in the footer")
    p.add_argument("--templates", type=Path, default=TEMPLATES, help="folder with README.md and privacy.md")
    p.add_argument("--out", type=Path, help="only render the pages into this folder; no GitHub calls")
    a = p.parse_args(argv)
    if not SLUG.fullmatch(a.slug):
        p.error("slug must be 1-92 characters of letters, digits, '.', '_' or '-'")

    today = date.today()
    pages = render(a.templates, {
        "app_name": a.app_name, "email": a.email, "publisher": a.publisher,
        "year": today.year, "today": today.isoformat(),
    })
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        for name, text in pages.items():
            (a.out / name).write_text(text, encoding="utf-8")
        print(f"Rendered {', '.join(pages)} into {a.out}")
        return 0

    gh = GitHub(token())
    owner = gh.must("GET", "/user")["login"]
    repo = f"{a.slug}-support"
    site = f"https://{owner.lower()}.github.io/{repo}/"
    print(f"== {a.app_name}: {owner}/{repo} ==")
    branch = ensure_repo(gh, owner, repo, a.app_name, site)["default_branch"]
    pages_site = check_pages(gh, owner, repo, branch)  # checks run before any write, so a conflict changes nothing
    check_root(gh, owner, repo, branch)
    for name, text in pages.items():
        put_file(gh, owner, repo, branch, name, text)
    if pages_site:
        print("  GitHub Pages already enabled")
    else:
        pages_site = gh.must("POST", f"/repos/{owner}/{repo}/pages", {"source": {"branch": branch, "path": "/"}})
        print("  GitHub Pages enabled")
    site = (pages_site or {}).get("html_url") or site
    site = site if site.endswith("/") else site + "/"
    print(f"\n  Support URL: {site}\n  Privacy URL: {site}privacy.html")
    print("  GitHub deploys asynchronously; a new site can take up to 10 minutes to appear.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
