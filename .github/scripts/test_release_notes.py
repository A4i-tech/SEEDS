import json, os, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(__file__))
os.environ["GITHUB_REPOSITORY"] = "o/r"
import release_notes as rn


SHA = "a" * 40


def pr(n, title, oid, closes=(), body=""):
    nodes = [{"number": c, "url": f"https://github.com/o/.github/issues/{c}", "title": f"Ticket {c}", "repository": {"nameWithOwner": "o/.github"}} for c in closes]
    return {"number": n, "title": title, "url": f"https://github.com/o/r/pull/{n}", "body": body, "mergeCommit": {"oid": oid}, "closingIssuesReferences": {"nodes": nodes}}


class Notes(unittest.TestCase):
    def body_file(self, text):
        fd, path = tempfile.mkstemp(suffix=".md")
        self.addCleanup(os.remove, path)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        return path

    def render(self, prs, comments, ancestors=True):
        def fake_gh(*a):
            if a[1].endswith("/comments"):
                return "\n".join(json.dumps(c) for c in comments[int(a[1].split("/")[-2])])
            raise AssertionError(a)
        with mock.patch.object(rn, "merged_prs", return_value=prs), mock.patch.object(rn, "gh", fake_gh), \
             mock.patch.object(rn, "tested", return_value=ancestors), mock.patch.object(rn, "run", return_value="abc"):
            return rn.bullets("o/r", "a..b")[0]

    def test_pass_fail_none_loose_and_stale(self):
        c = lambda url, body, at="2026-12-01": {"url": url, "body": body, "at": at, "assoc": "MEMBER"}
        lines = self.render(
            [pr(1, "A", "a" * 40, [10]), pr(2, "B", "b" * 40, [11]), pr(3, "C", "c" * 40, [12]), pr(4, "Loose", "d" * 40)],
            {10: [c("u10", f'<!-- release-verify: pass sha={SHA} -->')],
             11: [c("u11", f'<!-- release-verify: fail sha={SHA} note="wording" -->')],
             12: [c("old", f'<!-- release-verify: pass sha={SHA} -->', "2026-11-01"), c("new", "no marker here", "2026-12-02")]})
        self.assertEqual(lines[0], "- [✔️](u10) Ticket 10 ([#10](https://github.com/o/.github/issues/10)), [PR #1](https://github.com/o/r/pull/1) https://github.com/o/r/commit/aaaaaaaa")
        self.assertIn("⚠️ Ticket 11 ([#11](u11))", lines[1]); self.assertTrue(lines[1].endswith("(wording)"))
        self.assertIn("[✔️](old) Ticket 12", lines[2])
        self.assertEqual(lines[3], "- Loose ([PR #4](https://github.com/o/r/pull/4)) https://github.com/o/r/commit/dddddddd")

    def test_unverified_pr_noted(self):
        lines = self.render([pr(1, "A", "a" * 40, [10])], {10: [{"url": "u", "body": f'<!-- release-verify: pass sha={SHA} -->', "at": "x", "assoc": "MEMBER"}]}, ancestors=False)
        self.assertTrue(lines[0].endswith("(PR #1 not yet verified)"))

    def test_no_marker(self):
        lines = self.render([pr(1, "A", "a" * 40, [10])], {10: []})
        self.assertTrue(lines[0].startswith("- Ticket 10 ([#10]") and lines[0].endswith("(no staging verification)"))

    def test_block_refresh_keeps_outside_text(self):
        with mock.patch.object(rn, "bullets", return_value=(["- x"], True)):
            old = f"intro\n{rn.START}\nold\n{rn.END}\noutro"
            out = rn.main("a..b", "2026.12.04", self.body_file(old))
        self.assertTrue(out.startswith("intro\n") and out.endswith("\noutro") and "- x" in out and "old" not in out)

    def test_broken_block_is_not_rewritten(self):
        for old in (f"x\n{rn.START}\nold", f"{rn.END}\nx\n{rn.START}", f"{rn.START}\n{rn.END}\n{rn.START}\n{rn.END}"):
            with mock.patch.object(rn, "bullets", return_value=(["- x"], True)), self.assertRaises(SystemExit):
                rn.main("a..b", "2026.12.04", self.body_file(old))

    def test_only_dated_release_titles_are_hidden(self):
        with mock.patch.object(rn, "run", return_value="s1\n"), mock.patch.object(rn, "gh") as g:
            g.side_effect = [json.dumps([3]).replace("[3]", "3"), json.dumps({"data": {"repository": {"pullRequest": {
                "number": 3, "title": "Release workflow fix", "url": "u/pull/3", "body": "", "baseRefName": rn.STAGING,
                "mergeCommit": {"oid": "s1"}, "closingIssuesReferences": {"nodes": []}}}}})]
            self.assertEqual([p["number"] for p in rn.merged_prs("o/r", "a..b")], [3])

    def test_refs_read_every_format(self):
        body = "Intro\n\nRefs: A4i-tech/.github#1\n- Refs https://github.com/A4i-tech/.github/issues/2 and a/b#3\n\n## Related issues\n\nA4i-tech/.github#4, A4i-tech/.github#5\n\n## Notes\n\nsee a/b#99"
        self.assertEqual(rn.refs_in(body), [("A4i-tech/.github", 1), ("A4i-tech/.github", 2), ("a/b", 3), ("A4i-tech/.github", 4), ("A4i-tech/.github", 5)])

    def test_text_without_markers_is_kept(self):
        with mock.patch.object(rn, "bullets", return_value=(["- x"], True)):
            out = rn.main("a..b", "2026.12.04", self.body_file("hand written\n"))
        self.assertTrue(out.startswith("hand written\n\n" + rn.START))

    def test_only_staging_prs_listed(self):
        def fake_run(*a):
            return "sha1\n" if a[:2] == ("git", "log") else ""
        nodes = {"1": {**pr(1, "A", "a" * 40), "baseRefName": "a4i/staging"}, "2": {**pr(2, "B", "b" * 40), "baseRefName": "feature/x"}}
        def fake_gh(*a):
            if a[1].endswith("/pulls"):
                return "1\n2"
            n = a[a.index("-F") + 1].split("=")[1]
            return json.dumps({"data": {"repository": {"pullRequest": nodes[n]}}})
        with mock.patch.object(rn, "run", fake_run), mock.patch.object(rn, "gh", fake_gh):
            self.assertEqual([p["number"] for p in rn.merged_prs("o/r", "a..b")], [1])

    def test_failed_lookup_raises(self):
        err = subprocess.CalledProcessError(1, "gh")
        with mock.patch.object(rn, "gh", side_effect=err), self.assertRaises(subprocess.CalledProcessError):
            rn.verification("o/.github", 1)

    def test_marker_needs_trusted_author_and_full_sha(self):
        def lookup(body, assoc="MEMBER"):
            row = json.dumps({"url": "u", "body": body, "at": "x", "assoc": assoc})
            with mock.patch.object(rn, "gh", return_value=row):
                return rn.verification("o/.github", 1)
        self.assertIsNotNone(lookup(f"<!-- release-verify: pass sha={SHA} -->"))
        self.assertIsNone(lookup(f"<!-- release-verify: pass sha={SHA} -->", "NONE"))
        self.assertIsNone(lookup("<!-- release-verify: pass sha=main -->"))
        self.assertIsNone(lookup("<!-- release-verify: pass sha=abc123 -->"))

    def test_tested_only_swallows_exit_one(self):
        def code(n):
            return mock.patch.object(rn.subprocess, "run", return_value=subprocess.CompletedProcess(["git"], n, "", ""))
        with code(0):
            self.assertTrue(rn.tested("a", "b"))
        with code(1):
            self.assertFalse(rn.tested("a", "b"))
        with code(128), self.assertRaises(subprocess.CalledProcessError):
            rn.tested("a", "b")

    def test_bare_ref_resolves_to_org_ticket_repo(self):
        asked = []
        def fake_gh(*a):
            asked.append(a[1])
            return json.dumps({"title": "T", "html_url": "u"})
        with mock.patch.object(rn, "gh", fake_gh):
            out = rn.tickets_of(pr(1, "A", "a" * 40, body="Refs #874"), rn.ticket_repo("o/SEEDS"))
        self.assertEqual(asked, ["repos/o/.github/issues/874"])
        self.assertIn(("o/.github", 874), out)

    def test_hotfix_listed_only_on_release_path(self):
        def fake_run(*a):
            return {"log": "sha1\n", "rev-parse": "headsha\n"}.get(a[1], "")
        def fake_gh(*a):
            if a[1].endswith("/pulls"):
                return "7" if "headsha" in a[1] else ""
            return json.dumps({"data": {"repository": {"pullRequest": {**pr(7, "Hotfix", "h" * 40), "baseRefName": "a4i/main"}}}})
        with mock.patch.object(rn, "run", fake_run), mock.patch.object(rn, "gh", fake_gh):
            self.assertEqual([p["number"] for p in rn.merged_prs("o/r", "a..b", release=True)], [7])
            self.assertEqual(rn.merged_prs("o/r", "a..b"), [])


if __name__ == "__main__":
    unittest.main()
