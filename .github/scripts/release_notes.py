#!/usr/bin/env python3
"""Build the release description: one bullet per ticket, PRs without a ticket listed by title.

usage: release_notes.py <git-range> <version> [existing-body-file]  (needs gh, GH_TOKEN, GITHUB_REPOSITORY)
A ticket's verification comment carries: <!-- release-verify: pass|fail sha=<tested commit> note="<optional>" -->
"""
import json, os, pathlib, re, subprocess, sys

START, END = "<!-- release-notes:start -->", "<!-- release-notes:end -->"
MARKER = re.compile(r'<!--\s*release-verify:\s*(pass|fail)\s+sha=(\S+?)(?:\s+note="([^"]*)")?\s*-->')
REF_LINE = re.compile(r"^\s*(?:[-*]\s*)?refs?\b:?", re.I)
REF_TOKEN = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)#(\d+)|(?<![\w/])#(\d+)")
STAGING = "a4i/staging"


def run(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def gh(*args):
    return run("gh", *args)


def merged_prs(repo, rng):
    owner, name = repo.split("/")
    seen = {}
    for sha in run("git", "log", "--format=%H", rng).split():
        rows = gh("api", f"repos/{repo}/commits/{sha}/pulls", "--jq",
                  f'.[] | select(.merge_commit_sha == "{sha}") | .number').split()
        for n in rows:
            if n not in seen:
                seen[n] = json.loads(gh("api", "graphql", "-F", f"number={n}", "-f", f"o={owner}", "-f", f"r={name}", "-f", "query=" + """
                  query($o: String!, $r: String!, $number: Int!) { repository(owner: $o, name: $r) { pullRequest(number: $number) {
                    number title url body baseRefName mergeCommit { oid }
                    closingIssuesReferences(first: 20) { nodes { number url title repository { nameWithOwner } } }
                  } } }"""))["data"]["repository"]["pullRequest"]
    return [p for p in seen.values() if p["baseRefName"] == STAGING and not re.match(r"(Release |Sync:)", p["title"])]


def refs_in(body):
    out, section = [], False
    for line in (body or "").splitlines():
        if re.match(r"#+\s", line):
            section = bool(re.search(r"related issues", line, re.I))
            continue
        if section or REF_LINE.match(line):
            for url_repo, url_num, repo, num, bare in REF_TOKEN.findall(line):
                if url_repo: out.append((url_repo, int(url_num)))
                elif repo: out.append((repo, int(num)))
                else: out.append((None, int(bare)))
    return out


def tickets_of(pr, home):
    out = {}
    for t in pr["closingIssuesReferences"]["nodes"]:
        out[(t["repository"]["nameWithOwner"], t["number"])] = (t["title"], t["url"])
    for repo, num in refs_in(pr["body"]):
        repo = repo or home
        if (repo, num) in out:
            continue
        d = json.loads(gh("api", f"repos/{repo}/issues/{num}"))
        if "pull_request" not in d:
            out[(repo, num)] = (d["title"], d["html_url"])
    return out


def verification(repo, num):
    best = None
    for line in gh("api", f"repos/{repo}/issues/{num}/comments", "--paginate", "--jq",
                   ".[] | {url: .html_url, body, at: .created_at}").splitlines():
        c = json.loads(line)
        m = MARKER.search(c["body"] or "")
        if m and (best is None or c["at"] > best[0]):
            best = (c["at"], c["url"], *m.groups())
    return best


def tested(oid, sha):
    return subprocess.run(["git", "merge-base", "--is-ancestor", oid, sha], capture_output=True).returncode == 0


def short(pr):
    oid = pr["mergeCommit"]["oid"]
    return f"{pr['url'].rsplit('/pull/', 1)[0]}/commit/{oid[:8]}"


def bullets(repo, rng):
    prs = merged_prs(repo, rng)
    by_ticket, loose = {}, []
    for pr in prs:
        ts = tickets_of(pr, repo)
        for key, val in ts.items():
            by_ticket.setdefault(key, [val, []])[1].append(pr)
        if not ts:
            loose.append(pr)
    lines = []
    for (trepo, num), ((title, url), tprs) in sorted(by_ticket.items(), key=lambda kv: kv[0][1]):
        prlinks = ", ".join(f"[PR #{p['number']}]({p['url']}) {short(p)}" for p in tprs)
        v = verification(trepo, num)
        notes = []
        if v is None:
            mark, link, notes = "", url, ["no staging verification"]
        else:
            _, curl, status, sha, note = v
            mark = f"[✔️]({curl}) " if status == "pass" else "⚠️ "
            link = url if status == "pass" else curl
            if note:
                notes.append(note)
            notes += [f"PR #{p['number']} not yet verified" for p in tprs if not tested(p["mergeCommit"]["oid"], sha)]
        suffix = f" ({'; '.join(notes)})" if notes else ""
        lines.append(f"- {mark}{title} ([#{num}]({link})), {prlinks}{suffix}")
    lines += [f"- {p['title']} ([PR #{p['number']}]({p['url']})) {short(p)}" for p in loose]
    return lines, bool(run("git", "log", "--format=%H", "-1", rng).strip())


def block(repo, rng, version):
    lines, has_commits = bullets(repo, rng)
    body = "\n".join(lines) if lines else ("No linked changes in this release." if has_commits else "No changes since the last release.")
    return f"{START}\n## Release {version}\n\n{body}\n{END}"


def main(rng, version, existing=None):
    new = block(os.environ["GITHUB_REPOSITORY"], rng, version)
    old = pathlib.Path(existing).read_text() if existing else ""
    if START in old and END in old:
        head, rest = old.split(START, 1)
        return head + new + rest.split(END, 1)[1]
    return old.rstrip() + "\n\n" + new if old.strip() else new


if __name__ == "__main__":
    print(main(*sys.argv[1:4]))
