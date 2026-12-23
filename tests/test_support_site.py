import io
import json
import shlex
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support_site  # noqa: E402

VALUES = {"app_name": "Demo App", "email": "help-desk-contact", "publisher": "Example Apps",
          "year": 2026, "today": "2026-01-02"}
ARGS = ["demo", "Demo App", "--email", "contact", "--publisher", "P"]
PAGES = ("README.md", "privacy.md")
GIT = "/repos/me/demo-support/git"
COMMIT = {
    ("GET", f"{GIT}/ref/heads/main"): (200, {"object": {"sha": "c0"}}),
    ("GET", f"{GIT}/commits/c0"): (200, {"tree": {"sha": "t0"}}),
    ("POST", f"{GIT}/trees"): (201, {"sha": "t1"}),
    ("POST", f"{GIT}/commits"): (201, {"sha": "c1"}),
}
EXISTING = {
    **COMMIT,
    ("GET", "/user"): (200, {"login": "me"}),
    ("GET", "/repos/me/demo-support"): (200, {"default_branch": "main", "private": False}),
    ("GET", "/repos/me/demo-support/pages"): (200, {
        "source": {"branch": "main", "path": "/"}, "html_url": "https://me.github.io/demo-support/"}),
}


class FakeGitHub:
    """Records calls and answers from a {(method, path): (status, body)} table.
    Unknown GETs return 404 (not found), unknown writes 201 (created)."""

    token = "secret-token"

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def call(self, method, path, body=None):
        self.calls.append((method, path, body))
        return self.answers.get((method, path), (404, None) if method == "GET" else (201, {}))

    must = support_site.GitHub.must
    fail = support_site.GitHub.fail

    def writes(self):
        return [(m, p, b) for m, p, b in self.calls if m != "GET"]


def run_main(gh, argv=ARGS):
    with mock.patch.object(support_site, "token", return_value="t"), \
            mock.patch.object(support_site, "GitHub", return_value=gh), redirect_stdout(io.StringIO()) as out:
        rc = support_site.main(argv)
    return rc, out.getvalue()


def contents(path):
    return ("GET", f"/repos/me/demo-support/contents/{path}?ref=c0")


class RenderTest(unittest.TestCase):
    def test_all_placeholders_filled(self):
        pages = support_site.render(support_site.TEMPLATES, VALUES)
        self.assertEqual(set(pages), set(PAGES))
        for text in pages.values():
            self.assertNotIn("$", text)
            self.assertIn("Demo App", text)
            self.assertIn("help-desk-contact", text)
            self.assertIn("© 2026 Example Apps", text)
        self.assertIn("_Last updated: 2026-01-02_", pages["privacy.md"])

    def test_missing_value_fails(self):
        with self.assertRaises(KeyError):
            support_site.render(support_site.TEMPLATES, {"app_name": "x"})

    def test_out_renders_without_network(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(support_site, "GitHub", side_effect=AssertionError("network used")), \
                redirect_stdout(io.StringIO()):
            out = Path(d) / "preview"
            rc = support_site.main(ARGS + ["--out", str(out)])
            written = {p.name: p.read_text(encoding="utf-8") for p in out.iterdir()}
        self.assertEqual(rc, 0)
        self.assertEqual(set(written), set(PAGES))
        self.assertTrue(written["privacy.md"].startswith("# Privacy Policy for Demo App"))

    def test_out_refuses_existing_file(self):
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "privacy.md"
            page.write_text("mine", encoding="utf-8")
            with self.assertRaises(SystemExit) as e:
                support_site.main(ARGS + ["--out", d])
            self.assertIn(str(page), str(e.exception))
            self.assertEqual([p.name for p in Path(d).iterdir()], ["privacy.md"])
            self.assertEqual(page.read_text(encoding="utf-8"), "mine")

    def test_out_refuses_links_and_files_created_after_check(self):
        for name, kind in (("privacy.md", "dangling"), ("README.md", "file"),
                           ("privacy.md", "file"), ("README.md", "link"), ("privacy.md", "link")):
            with self.subTest(name=name, kind=kind), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                page = root / name
                target = root / "README.md" if kind == "dangling" else root / "original"
                if kind == "dangling":
                    page.symlink_to(target)
                elif kind == "link":
                    target.write_text("original", encoding="utf-8")
                original_open = Path.open

                def raced_open(path, *args, **kwargs):
                    if path == page and kind != "dangling":
                        if kind == "link":
                            page.symlink_to(target)
                        else:
                            with original_open(page, "w", encoding="utf-8") as f:
                                f.write("original")
                    return original_open(path, *args, **kwargs)

                with mock.patch.object(Path, "open", raced_open), self.assertRaises(SystemExit) as e:
                    support_site.main(ARGS + ["--out", d])
                self.assertIn(str(page) + " exists;", str(e.exception))
                self.assertNotIn("\n", str(e.exception))
                if kind == "dangling":
                    self.assertFalse(target.exists())
                    self.assertTrue(page.is_symlink())
                else:
                    self.assertEqual(page.read_text(encoding="utf-8"), "original")
                    if kind == "link":
                        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_bad_slug_rejected(self):
        for slug in ("my app", "a/b", "x" * 93, ""):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
                support_site.main([slug] + ARGS[1:] + ["--out", "preview"])


class TokenTest(unittest.TestCase):
    def test_invalid_token_rejected_without_echo(self):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": "abc\ndef"}):
            with self.assertRaises(SystemExit) as e:
                support_site.token()
        self.assertNotIn("abc", str(e.exception))

    def test_env_token_used(self):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": " ghp_x "}):
            self.assertEqual(support_site.token(), "ghp_x")

    def test_gh_token_requested_for_github_com(self):
        with mock.patch.dict("os.environ", {"GITHUB_TOKEN": ""}), \
                mock.patch.object(support_site.subprocess, "run") as run:
            run.return_value.stdout = "ghp_x\n"
            self.assertEqual(support_site.token(), "ghp_x")
        self.assertIn("--hostname github.com", " ".join(run.call_args[0][0]))


class MainFlowTest(unittest.TestCase):
    def test_new_repo(self):
        gh = FakeGitHub({
            **COMMIT,
            ("GET", "/user"): (200, {"login": "me"}),
            ("GET", "/repos/me/demo-support"): (404, None),
            ("POST", "/user/repos"): (201, {"default_branch": "main", "private": False}),
            ("GET", "/repos/me/demo-support/pages"): (404, None),
            ("POST", "/repos/me/demo-support/pages"): (201, {"html_url": "https://me.github.io/demo-support/"}),
        })
        rc, out = run_main(gh)
        self.assertEqual(rc, 0)
        w = gh.writes()
        self.assertEqual([(m, p) for m, p, _ in w], [
            ("POST", "/user/repos"),
            ("POST", f"{GIT}/trees"),
            ("POST", f"{GIT}/commits"),
            ("PATCH", f"{GIT}/refs/heads/main"),
            ("POST", "/repos/me/demo-support/pages")])
        self.assertFalse(w[0][2]["private"])
        self.assertIn("Privacy URL: https://me.github.io/demo-support/privacy.html", out)

    def test_update_puts_both_files_in_one_commit(self):
        gh = FakeGitHub(EXISTING)
        _, out = run_main(gh, ARGS + ["--update"])
        self.assertIn("published README.md, privacy.md; commit c1", out)
        w = gh.writes()
        self.assertEqual([(m, p) for m, p, _ in w], [("POST", f"{GIT}/trees"), ("POST", f"{GIT}/commits"),
                                                     ("PATCH", f"{GIT}/refs/heads/main")])
        self.assertEqual(w[0][2]["base_tree"], "t0")
        self.assertEqual([(f["path"], f["mode"]) for f in w[0][2]["tree"]], [(n, "100644") for n in PAGES])
        self.assertEqual((w[1][2]["tree"], w[1][2]["parents"]), ("t1", ["c0"]))
        self.assertEqual(w[2][2], {"sha": "c1"})
        readme = (Path(support_site.__file__).parent / "README.md").read_text(encoding="utf-8")
        command = next(line for line in readme.splitlines() if line.startswith('python3 -I -c "'))
        program = shlex.split(command.replace("COMMIT_ID", "c1"))[3]
        for failure in (False, True):
            with mock.patch.object(support_site.subprocess, "run") as run:
                if failure:
                    run.side_effect = support_site.subprocess.CalledProcessError(1, "git revert")
                    with self.assertRaises(support_site.subprocess.CalledProcessError):
                        exec(program, {})
                else:
                    exec(program, {})
                expected = [mock.call(["git", "revert", "--no-edit", "c1"], check=True)]
                if not failure:
                    expected.append(mock.call(["git", "push"], check=True))
                self.assertEqual(run.call_args_list, expected)

    def test_unchanged_tree_makes_no_commit(self):
        gh = FakeGitHub({**EXISTING, ("POST", f"{GIT}/trees"): (201, {"sha": "t0"})})
        rc, out = run_main(gh, ARGS + ["--update"])
        self.assertEqual(rc, 0)
        self.assertEqual([p for _, p, _ in gh.writes()], [f"{GIT}/trees"])
        self.assertIn("unchanged", out)
        self.assertNotIn("commit", out)
        self.assertNotIn("c0", out)
        self.assertNotIn("c1", out)

    def test_existing_repo_without_update_refused_before_writes(self):
        gh = FakeGitHub(EXISTING)
        with self.assertRaises(SystemExit) as e:
            run_main(gh)
        self.assertIn("--update", str(e.exception))
        self.assertEqual(gh.writes(), [])

    def test_branch_name_is_url_encoded(self):
        ref = f"{GIT}/ref/heads/release/a%2Bb"
        gh = FakeGitHub({**EXISTING, ("GET", ref): (200, {"object": {"sha": "c0"}}),
                         ("GET", "/repos/me/demo-support"): (200, {"default_branch": "release/a+b"}),
                         ("GET", "/repos/me/demo-support/pages"): (404, None)})
        run_main(gh, ARGS + ["--update"])
        self.assertIn(("GET", ref, None), gh.calls)
        self.assertEqual(gh.writes()[-2][1], f"{GIT}/refs/heads/release/a%2Bb")

    def test_private_repo_refused_before_writes(self):
        gh = FakeGitHub({("GET", "/user"): (200, {"login": "me"}),
                         ("GET", "/repos/me/demo-support"): (200, {"default_branch": "main", "private": True})})
        with self.assertRaises(SystemExit):
            run_main(gh)
        self.assertEqual(gh.writes(), [])

    def test_pages_from_other_source_refused_before_writes(self):
        for pages in ({"source": {"branch": "gh-pages", "path": "/"}},
                      {"source": {"branch": "main", "path": "/docs"}},
                      {"build_type": "workflow", "source": {"branch": "main", "path": "/"}}):
            gh = FakeGitHub({("GET", "/user"): (200, {"login": "me"}),
                             ("GET", "/repos/me/demo-support"): (200, {"default_branch": "main"}),
                             ("GET", "/repos/me/demo-support/pages"): (200, pages)})
            with self.assertRaises(SystemExit):
                run_main(gh, ARGS + ["--update"])
            self.assertEqual(gh.writes(), [])

    def test_api_errors_stop(self):
        cases = [
            ({("GET", "/repos/me/r"): (500, {"message": "boom"})},
             lambda gh: support_site.ensure_repo(gh, "me", "r", "Demo", "x", True)),
            ({("GET", "/repos/me/r/pages"): (403, {"message": "no"})},
             lambda gh: support_site.check_pages(gh, "me", "r", "main")),
            ({**EXISTING, ("GET", f"{GIT}/ref/heads/main"): (502, "<html>bad gateway</html>")},
             lambda gh: run_main(gh, ARGS + ["--update"])),
        ]
        for answers, step in cases:
            gh = FakeGitHub(answers)
            with self.assertRaises(SystemExit) as e:
                step(gh)
            self.assertIn("HTTP", str(e.exception))
            self.assertEqual(gh.writes(), [])

    def test_root_conflicts_refused_before_writes(self):
        for name in ("index.html", "index.htm", "index.md", "index.markdown", "privacy.html", "privacy.markdown",
                     ".nojekyll", "_config.yml"):
            gh = FakeGitHub({**EXISTING, contents(name): (200, {"sha": "x"})})
            with self.assertRaises(SystemExit) as e:
                run_main(gh, ARGS + ["--update"])
            self.assertIn(name, str(e.exception))
            self.assertEqual(gh.writes(), [])

    def test_page_directories_stop_before_writes_but_files_allow_update(self):
        for name in PAGES:
            for directory in (True, False):
                with self.subTest(name=name, directory=directory):
                    answers = {**EXISTING, contents(name): (200, [{"name": "child.md"}]
                                                          if directory else {"type": "file", "sha": "old"})}
                    calls = []

                    def response(req, timeout):
                        key = (req.get_method(), req.full_url[len(support_site.API):])
                        calls.append(key)
                        status, body = answers.get(key, (404, None) if key[0] == "GET" else (201, {}))
                        result = mock.MagicMock()
                        result.__enter__.return_value = mock.Mock(
                            status=status, read=lambda: json.dumps(body).encode())
                        return result

                    with mock.patch.object(support_site.OPENER, "open", side_effect=response), \
                            mock.patch.object(support_site, "token", return_value="test-token"), \
                            redirect_stdout(io.StringIO()):
                        if directory:
                            with self.assertRaises(SystemExit) as e:
                                support_site.main(ARGS + ["--update"])
                            self.assertIn("contents/" + name, str(e.exception))
                            self.assertTrue(all(method == "GET" for method, _ in calls))
                        else:
                            self.assertEqual(support_site.main(ARGS + ["--update"]), 0)
                            self.assertIn(("PATCH", f"{GIT}/refs/heads/main"), calls)

    def test_page_folder_added_after_check_refuses_ref_update(self):
        for name in PAGES:
            with self.subTest(name=name):
                gh = FakeGitHub({**EXISTING,
                                 ("GET", "/repos/me/demo-support/pages"): (404, None),
                                 ("GET", f"{GIT}/commits/c2"): (200, {"tree": {"sha": "t2"}})})
                branch = {"head": "c0", "files": {}}
                call = gh.call

                def raced_call(method, path, body=None):
                    result = call(method, path, body)
                    if (method, path) == ("GET", f"{GIT}/ref/heads/main"):
                        return 200, {"object": {"sha": branch["head"]}}
                    if (method, path) == contents("privacy.md"):
                        branch["head"] = "c2"
                        branch["files"] = {name + "/child.md": "keep me"}
                    if (method, path) == ("PATCH", f"{GIT}/refs/heads/main"):
                        commit = next(b for m, p, b in gh.calls if (m, p) == ("POST", f"{GIT}/commits"))
                        if not body.get("force") and commit["parents"] != [branch["head"]]:
                            return 422, {"message": "Update is not a fast forward"}
                        branch["head"] = body["sha"]
                        branch["files"] = dict.fromkeys(PAGES, "generated")
                    return result

                with mock.patch.object(gh, "call", side_effect=raced_call), self.assertRaises(SystemExit) as e:
                    run_main(gh, ARGS + ["--update"])
                self.assertIn("HTTP 422", str(e.exception))
                self.assertEqual(branch, {"head": "c2", "files": {name + "/child.md": "keep me"}})
                head_call = ("GET", f"{GIT}/ref/heads/main", None)
                self.assertEqual(gh.calls.count(head_call), 1)
                checks = [(m, p) for m, p, _ in gh.calls if "/contents/" in p]
                self.assertEqual(len(checks), 10)
                self.assertTrue(all(p.endswith("?ref=c0") for _, p in checks))
                self.assertLess(gh.calls.index(head_call), gh.calls.index((*checks[0], None)))
                writes = gh.writes()
                self.assertEqual(writes[0][2]["base_tree"], "t0")
                self.assertEqual(writes[1][2]["parents"], ["c0"])
                self.assertEqual(writes[-1], ("PATCH", f"{GIT}/refs/heads/main", {"sha": "c1"}))
                self.assertEqual(gh.calls[-1], writes[-1])

    def test_redirect_on_write_is_failure_and_token_redacted(self):
        gh = FakeGitHub({**EXISTING, ("POST", f"{GIT}/trees"): (307, {"echo": "Bearer secret-token"})})
        with self.assertRaises(SystemExit) as e, redirect_stdout(io.StringIO()) as out:
            support_site.publish(gh, "me", "demo-support", "main", {"a.md": "x"}, "c0")
        self.assertIn("HTTP 307", str(e.exception))
        self.assertNotIn("secret-token", str(e.exception))
        self.assertNotIn("published", out.getvalue())

    def test_non_json_error_body_keeps_status(self):
        err = support_site.urllib.error.HTTPError("u", 502, "Bad Gateway", {}, io.BytesIO(b"<html>bad</html>"))
        with mock.patch.object(support_site.OPENER, "open", side_effect=err):
            status, body = support_site.GitHub("t").call("GET", "/x")
        self.assertEqual((status, body), (502, "<html>bad</html>"))

    def test_network_error_stops(self):
        for err in (support_site.urllib.error.URLError("offline secret-token"), socket.timeout("timed out")):
            with mock.patch.object(support_site.OPENER, "open", side_effect=err), \
                    self.assertRaises(SystemExit) as e:
                support_site.GitHub("secret-token").call("GET", "/x")
            self.assertIn("GET /x failed", str(e.exception))
            self.assertNotIn("secret-token", str(e.exception))

    def test_non_json_success_stops(self):
        with mock.patch.object(support_site.OPENER, "open") as opened:
            opened.return_value.__enter__.return_value = mock.Mock(status=200, read=lambda: b"<html>login</html>")
            with self.assertRaises(SystemExit) as e:
                support_site.GitHub("t").call("GET", "/x")
        self.assertIn("HTTP 200", str(e.exception))

    def test_202_is_not_success(self):
        gh = FakeGitHub({**EXISTING, ("PATCH", f"{GIT}/refs/heads/main"): (202, {})})
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()) as out:
            support_site.publish(gh, "me", "demo-support", "main", {"a.md": "x"}, "c0")
        self.assertNotIn("published", out.getvalue())

    def test_token_redacted_before_truncation(self):
        gh = FakeGitHub({})
        body = "x" * 290 + gh.token  # an echoed token straddling the 300-character cut
        with self.assertRaises(SystemExit) as e:
            gh.fail("GET", "/x", 502, body)
        self.assertNotIn(gh.token[:5], str(e.exception))

    def test_redirects_are_not_followed(self):
        self.assertIsNone(support_site.NoRedirect().redirect_request(None, None, 307, "", {}, "u"))


if __name__ == "__main__":
    unittest.main()
