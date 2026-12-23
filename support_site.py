#!/usr/bin/env python3
"""Create a support page and privacy policy for a mobile app, hosted free on GitHub Pages.

Renders templates/README.md (support page) and templates/privacy.md (privacy policy),
pushes them in one commit to a public repository named <slug>-support and enables GitHub Pages.
An existing repository is only changed with --update, which replaces README.md and privacy.md in it.

Usage:
    python3 support_site.py <slug> "<App Name>" --email "<support email>" --publisher "Example Apps"
    python3 support_site.py <slug> "<App Name>" --email ... --publisher ... --update          # existing repository
    python3 support_site.py <slug> "<App Name>" --email ... --publisher ... --out ./preview   # render only

Token: GITHUB_TOKEN environment variable, else `gh auth token --hostname github.com` (GitHub CLI).
"""

import argparse
import http.client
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
        """Return (status, parsed JSON or raw text). HTTP errors and redirects are returned, not raised.
        A network failure, or a success that is not a JSON object, stops the script."""
        data = json.dumps(body).encode() if body is not None else None
        headers = dict(self.headers)
        if method == "GET" and "/contents/" in path:
            headers["Accept"] = "application/vnd.github.object+json"  # an object for folders and files over 1 MB too
        req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
        try:
            try:
                with OPENER.open(req, timeout=30) as r:
                    status, raw = r.status, r.read()
            except urllib.error.HTTPError as e:
                status, raw = e.code, e.read()
        except (OSError, http.client.HTTPException) as e:  # includes URLError and timeouts
            raise SystemExit(f"{method} {path} failed: {e}")
        try:
            out = json.loads(raw) if raw else None
        except ValueError:  # e.g. an HTML error page from a proxy
            out = raw.decode("utf-8", "replace")
        if status in (200, 201) and not isinstance(out, dict):
            self.fail(method, path, status, out)
        return status, out

    def must(self, method: str, path: str, body=None):
        """Return the response body; only 200 and 201 (the documented successes of every call here) pass."""
        status, out = self.call(method, path, body)
        if status not in (200, 201):
            self.fail(method, path, status, out)
        return out

    def fail(self, method: str, path: str, status: int, out):
        """Stop with the HTTP status; the token is redacted before truncation in case a proxy echoes it."""
        detail = str(out).replace(self.token, "[redacted]")
        raise SystemExit(f"{method} {path} failed: HTTP {status} {detail[:300]}")


def ensure_repo(gh: GitHub, owner: str, repo: str, app_name: str, homepage: str, update: bool) -> dict:
    """Return the repository, creating it public if missing; refuse a private one, or any without --update."""
    status, out = gh.call("GET", f"/repos/{owner}/{repo}")
    if status == 200:
        if out.get("private"):
            raise SystemExit(f"{owner}/{repo} exists and is private; make it public or choose another slug.")
        if not update:
            raise SystemExit(f"{owner}/{repo} exists; --update replaces README.md and privacy.md in it.")
        print(f"  repo {owner}/{repo} exists")
        return out
    if status != 404:
        gh.fail("GET", f"/repos/{owner}/{repo}", status, out)
    out = gh.must("POST", "/user/repos", {
        "name": repo,
        "description": f"Support and privacy policy for {app_name}",
        "homepage": homepage,
        "private": False,
        "auto_init": True,  # initial commit, so there is a branch to commit to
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
    for name in ("index.html", "index.htm", "index.md", "index.markdown", "privacy.html", "privacy.markdown",
                 ".nojekyll", "_config.yml"):
        status, out = gh.call("GET", f"/repos/{owner}/{repo}/contents/{name}?{ref}")
        if status == 200:
            raise SystemExit(f"{owner}/{repo} has {name} in its root, which conflicts with the generated pages; "
                             "remove it first.")
        if status != 404:
            gh.fail("GET", f"contents/{name}", status, out)


def publish(gh: GitHub, owner: str, repo: str, branch: str, pages: dict) -> None:
    """Put all pages into one commit, so a failure publishes none of them; unchanged pages make no commit."""
    git = f"/repos/{owner}/{repo}/git"
    ref = urllib.parse.quote(branch)
    parent = gh.must("GET", f"{git}/ref/heads/{ref}")["object"]["sha"]
    current = gh.must("GET", f"{git}/commits/{parent}")["tree"]["sha"]
    tree = gh.must("POST", f"{git}/trees", {"base_tree": current, "tree": [
        {"path": name, "mode": "100644", "type": "blob", "content": text} for name, text in pages.items()]})["sha"]
    if tree == current:
        print(f"  {', '.join(pages)} unchanged")
        return
    commit = gh.must("POST", f"{git}/commits", {
        "message": "Update support page and privacy policy", "tree": tree, "parents": [parent]})["sha"]
    gh.must("PATCH", f"{git}/refs/heads/{ref}", {"sha": commit})
    print(f"  published {', '.join(pages)}")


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
    p.add_argument("--update", action="store_true",
                   help="replace README.md and privacy.md in an existing repository")
    a = p.parse_args(argv)
    if not SLUG.fullmatch(a.slug):
        p.error("slug must be 1-92 characters of letters, digits, '.', '_' or '-'")

    today = date.today()
    pages = render(a.templates, {
        "app_name": a.app_name, "email": a.email, "publisher": a.publisher,
        "year": today.year, "today": today.isoformat(),
    })
    if a.out:
        for name in pages:
            if (a.out / name).exists():
                raise SystemExit(f"{a.out / name} exists; choose another folder or remove the file first.")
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
    branch = ensure_repo(gh, owner, repo, a.app_name, site, a.update)["default_branch"]
    pages_site = check_pages(gh, owner, repo, branch)  # checks run before the commit, so a conflict changes nothing
    check_root(gh, owner, repo, branch)
    publish(gh, owner, repo, branch, pages)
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
