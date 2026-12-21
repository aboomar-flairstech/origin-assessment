# Testing the `origin-assessment` skill

This guide is for people; Claude reads only `SKILL.md`. The skill in this folder turns what Origin knows about a client project
into the 11-report "M1 Assessment". Every report comes as a technical Markdown file and a client
Word file, and there is a one-page HTML viewer for the whole set. This page tells a tester how to
run it and what to check.

Branch: `mmh/mcp-scan-report-tools`. This branch also adds the two read-only scan MCP tools,
`list_scan_runs` and `get_scan_report`.

## 1. Before you start

| Need | Why | How to check |
|---|---|---|
| Claude Code, opened in this repository on this branch | The skill loads from `.claude/skills/` | Ask Claude "what skills do you have?": `origin-assessment` should be listed |
| The Origin MCP connector, signed in | Every fact comes from it | `claude mcp add --transport http origin-staging https://origin.aimy.flairstech.com/api/mcp`, then `/mcp` → sign in with your Origin account |
| Membership of the project you assess (team access) | The tools answer "not found" otherwise | "list my Origin projects" shows it |
| Python 3.10 or newer | Word files and the viewer page. No add-ons; `PyMuPDF` is optional, for page previews | `python --version` |
| Microsoft Edge or Google Chrome | Draws the diagrams for the Word files | Edge is installed on Windows by default |
| Microsoft Word (or LibreOffice) | Turns the Word files into page images for the visual check | Optional. Without it, open the `.docx` files by hand |
| Internet, the first time only | The viewer downloads its diagram library once (pinned version, checksum-checked) into `assets/vendor/` | — |

### Sharing the skill

```powershell
python -I .claude/skills/origin-assessment/scripts/build_package.py docs-untracked/origin-client-kit/Origin-Assessment-Kit --client
```

This writes `2-Skill-and-MCP`: the skill as one `SKILL.md` and the Origin connection as `mcp-config.json`. The scripts are
stored at the end of `SKILL.md` and the AI unpacks them to the temp folder. Both work in any AI app that supports MCP
connections and can run Python. `--client` leaves out our internal rules, which are listed in
`scripts/client_edition.py`; without it you get the team edition. Edit this folder and build again; never edit the output.

The skill also shows what Origin requests use: a short note under an answer, at most every 15 minutes, with requests,
Origin calls, model and cost (`scripts/usage_note.py`; test it with
`python -B .claude/skills/origin-assessment/scripts/test_usage_note.py`). The AI runs it, so it works in any app. In
Claude Code and Codex the cost comes from the app's own token record; in other apps it is an estimate and says so. Prices
come live from the public list that Origin's own price sync uses, so there is no price to maintain.

## 2. Run it

In Claude Code, from the repository root, ask for example:

> Use the origin-assessment skill to produce all 11 reports for the Origin project `<name>`,
> client `<display name>`.

The skill first runs its pre-checks:
- The connector answers.
- The project and its repositories are found.
- Each repository is indexed.
- The wiki exists.
- A completed security scan exists.

It then asks you for the scope, the modernization target and any constraints. Answer them, then let
it run. A full set takes **about 1–1.5 hours** and uses several parallel sub-agents, so expect high
token use.

Output goes to `docs-untracked/<client>-assessment/<date>/`. Git ignores this folder. **Never move
client reports into a tracked folder or commit them.**

```
technical/01…11-*.md      the deep dives
user/NN-*_<Client>.docx   the client versions (sources in user/src/)
evidence/wiki-business/   the full Business wiki export
evidence/NN-tool-log.md   every Origin call behind each report
REVIEW.md                 consistency checks and the sign-off list
viewer/<Client>-assessment.html
```

## 3. What to check

1. **The pre-checks stop when they should.** Sign out of the connector, or pick a project you are
   not on, and the skill should stop and say why.
2. **Every number has a source.** Pick ten findings at random; each should name a file, symbol,
   route, wiki page, risk or scan issue that you can find in Origin, and its call should be in
   `evidence/NN-tool-log.md`.
3. **The same fact reads the same everywhere.** Route counts, versions, severities and IDs should
   match across reports. `REVIEW.md` lists what the skill checked; re-check two or three yourself.
4. **Leads stay leads.** Nothing marked `Lead` in a technical report should appear as a confirmed
   problem in a Word file.
5. **The sums add up.** Report 06's totals equal the sum of its lines, and report 09's option
   efforts are built from report 06.
6. **Gaps are visible.** Anything Origin cannot provide (package CVEs, end-of-life dates, live
   database details) should appear as "Not assessed in this phase — needs …", never as a guess.
7. **Diagrams draw.** Open the viewer and every report: no diagram should show "could not be
   drawn". The Word build prints a warning for any diagram it could not render.
8. **The Word files read well.** Look at the cover, the executive summary and one diagram page of
   each.
9. **The set is complete.** `python -I <skill-dir>/scripts/check_assessment.py <folder>` prints `complete`.
   Recommendations shows both the execution waves and the risk burn-down, and every Business Wiki page has
   its explanation, not only a diagram.

After changing the skill, run `python -I scripts/test_check_assessment.py`; it needs no Origin access.

Write what you find in the findings log (`docs/findings-log/`) if it is a gap in Origin or the
skill, or tell the skill's owner.

## 4. Known limitations (expected, not bugs in your run)

- **Multi-repository projects, until the fix is deployed:** the deployed connector's
  `get_repo_summary`, `get_contract_edges` and `inspect_symbol` read only one repository. Reports
  built on such a project say "Not assessed" for routes, CI jobs and call edges, and build those
  sections from the wiki and declarations instead. Once the multi-repository fix is deployed, the
  summary includes a `repositories` list and `repositoryAlias` scopes each repository. See
  `docs/findings-log/mcp-connector-gaps.md`.
- **The scan tools on staging:** `list_scan_runs` and `get_scan_report` appear on the deployed
  connector only after this branch is merged and deployed. Until then, the skill asks for the scan
  report's Markdown export (`report.md` from the project's Origin thread). Without the export,
  report 11 is marked "awaiting scan export".
- **Estimates:** reports 06 and 09 contain effort figures and a recommendation. They are marked
  "Awaiting sign-off" and are not final until the delivery lead signs them off.

## 5. Testing the new scan tools on their own

From `backend/`:

```powershell
npx jest src/modules/mcp/tools/scan-report.tools.spec.ts src/engine/security-scanner/persistence/scan-run-list.repository.spec.ts src/modules/mcp/mcp-tool-catalogue.spec.ts
```

Against real data, run the backend locally (`npm run start:dev --prefix backend`), connect a
client to `http://localhost:3000/api/mcp`, and then:

1. Ask for `list_scan_runs` on a project that has a finished `/scan`.
2. Ask for `get_scan_report`. Its `totals` must match the scan report message in that project's
   Origin thread.
3. Ask again from an account that is not on the project. Both tools must answer "not found".
