#!/usr/bin/env python3
"""Build the release description: one bullet per ticket, PRs without a ticket listed by title.

usage: release_notes.py <git-range> <version> [existing-body-file] [--release]  (needs gh, GH_TOKEN, GITHUB_REPOSITORY)
A ticket's verification comment carries: <!-- release-verify: pass|fail sha=<tested commit> note="<optional>" -->
"""
import json, os, pathlib, re, subprocess, sys

START, END = "<!-- release-notes:start -->", "<!-- release-notes:end -->"
MARKER = re.compile(r'<!--\s*release-verify:\s*(pass|fail)\s+sha=([0-9a-f]{40})(?:\s+note="([^"]*)")?\s*-->')
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}
REF_LINE = re.compile(r"^\s*(?:[-*]\s*)?refs?\b:?", re.I)
REF_TOKEN = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/(\d+)|([\w.-]+/[\w.-]+)#(\d+)|(?<![\w/])#(\d+)")
STAGING, MAIN = "a4i/staging", "a4i/main"


def run(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout


def gh(*args):
    return run("gh", *args)


def ticket_repo(repo):
    return repo.split("/")[0] + "/.github"


def merged_prs(repo, rng, release=False):
    owner, name = repo.split("/")
    seen = {}
    shas = run("git", "log", "--format=%H", rng).split()
    if release:
        shas.append(run("git", "rev-parse", "HEAD").strip())
    for sha in shas:
        rows = gh("api", f"repos/{repo}/commits/{sha}/pulls", "--jq",
                  f'.[] | select(.merge_commit_sha == "{sha}") | .number').split()
        for n in rows:
            if n not in seen:
                seen[n] = json.loads(gh("api", "graphql", "-F", f"number={n}", "-f", f"o={owner}", "-f", f"r={name}", "-f", "query=" + """
                  query($o: String!, $r: String!, $number: Int!) { repository(owner: $o, name: $r) { pullRequest(number: $number) {
                    number title url body baseRefName mergeCommit { oid }
                    closingIssuesReferences(first: 20) { nodes { number url title repository { nameWithOwner } } }
                  } } }"""))["data"]["repository"]["pullRequest"]
    bases = (STAGING, MAIN) if release else (STAGING,)
    return [p for p in seen.values() if p["baseRefName"] in bases and not re.match(r"(Release \d{4}\.|Sync:)", p["title"])]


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
                   ".[] | {url: .html_url, body, at: .created_at, assoc: .author_association}").splitlines():
        c = json.loads(line)
        m = MARKER.search(c["body"] or "") if c.get("assoc") in TRUSTED else None
        if m and (best is None or c["at"] > best[0]):
            best = (c["at"], c["url"], *m.groups())
    return best


def tested(oid, sha):
    r = subprocess.run(["git", "merge-base", "--is-ancestor", oid, sha], capture_output=True, text=True)
    if r.returncode in (0, 1):
        return r.returncode == 0
    raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)


def short(pr):
    oid = pr["mergeCommit"]["oid"]
    return f"{pr['url'].rsplit('/pull/', 1)[0]}/commit/{oid[:8]}"


def bullets(repo, rng, release=False):
    prs = merged_prs(repo, rng, release)
    by_ticket, loose = {}, []
    for pr in prs:
        ts = tickets_of(pr, ticket_repo(repo))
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


def block(repo, rng, version, release=False):
    lines, has_commits = bullets(repo, rng, release)
    body = "\n".join(lines) if lines else ("No linked changes in this release." if has_commits else "No changes since the last release.")
    return f"{START}\n## Release {version}\n\n{body}\n{END}"


def main(rng, version, existing=None, release=False):
    new = block(os.environ["GITHUB_REPOSITORY"], rng, version, release)
    old = pathlib.Path(existing).read_text() if existing else ""
    if START in old or END in old:
        if old.count(START) != 1 or old.count(END) != 1 or old.index(START) > old.index(END):
            sys.exit("Existing description has a broken release-notes block, fix it by hand.")
        head, rest = old.split(START, 1)
        return head + new + rest.split(END, 1)[1]
    return old.rstrip() + "\n\n" + new if old.strip() else new


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--release"]
    print(main(*args[:3], release="--release" in sys.argv))
