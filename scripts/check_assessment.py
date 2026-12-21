"""Completeness gate: is the assessment deep enough to hand over?

Usage:
    python -I check_assessment.py <assessment-folder>

Reads viewer-data.json (run build_viewer_data.py first), the technical reports and evidence/wiki-business/.
Prints one line per gap and exits 1 when there is any. build_viewer.py runs the same check and stops on a gap
unless it is given --draft. Fix a gap by collecting the missing evidence, never by padding the text.
"""

import json
import re
import sys
from pathlib import Path

# Per report: minimum words, table rows and diagrams for an estate of three or more applications (smaller estates
# scale down), then the sections its guide in SKILL.md Part 4 asks for. "a|b" accepts either wording. The minimums
# are about two thirds of an accepted three-repository assessment.
REPORTS = {
    1: (1600, 45, 3, ("system purpose", "business capability map", "per capability", "business rules",
                      "end-to-end flows", "data each capability owns", "external systems", "terms", "preservation list")),
    2: (900, 40, 1, ("portfolio summary", "cross-application data flow", "annotated file structure", "symbol inventory",
                     "relations", "core logic walkthroughs", "dead, deprecated and duplicated", "observations", "methodology")),
    3: (600, 18, 3, ("executive summary", "methodology", "system-level graph", "per-application graph",
                     "cross-application calls", "hotspots", "circular dependencies", "dead-code candidates", "limitations")),
    4: (600, 35, 1, ("executive summary", "technology stack", "declared dependencies", "vendored",
                     "where each key|where key", "private", "upgrade notes")),
    5: (700, 24, 0, ("executive summary", "current platform", "breaking-change scan", "architectural blockers",
                     "build and runtime requirements", "conflict register")),
    6: (950, 40, 0, ("how to read", "headline", "barrier", "test safety net", "security", "scope derivation")),
    7: (600, 26, 1, ("executive summary", "entities", "fields", "relationships", "stored procedures",
                     "data access patterns", "legacy", "cross-application data contracts")),
    8: (600, 16, 1, ("topology diagram", "deployable services", "build", "delivery pipeline",
                     "background and scheduled work", "runtime configuration", "external systems",
                     "testing in the pipeline", "observations")),
    9: (1500, 48, 1, ("in plain words", "executive summary", "the options", "matrix", "scope derivation",
                      "5-year cost|five-year cost", "recommendation and sequencing", "quick wins",
                      "product & business|product and business", "assumptions")),
    10: (1000, 20, 0, ("method", "executive summary", "register", "fix-first shortlist", "cross-cutting themes",
                       "remediation backlog")),
    11: (1000, 20, 0, ("summary", "confirmed critical|issue table", "exposure check", "leads", "business-logic bugs",
                       "recommended order")),
}
DETAIL_COLUMNS = ("impact", "fix", "remediation", "evidence", "why", "steps")
POINTER = re.compile(r"^(see|refer to)\b.{0,40}$|^(tbd|n/?a|it depends|correct and regression-test)\W*$", re.I)
AXES = ("effort", "risk", "time", "reversibility", "cost")
MIN_WIKI_WORDS = 60


def words(text):
    return len(re.findall(r"\w[\w'./-]*", str(text or "")))


def without_fences(text):
    return re.sub(r"^```.*?^```", "", text, flags=re.M | re.S)


def table_cells(text):
    """(column name, [cells]) for each column of each pipe table."""
    lines, i = without_fences(text).splitlines(), 0
    split = lambda line: [c.strip() for c in line.strip().strip("|").split("|")]
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*:?-{2,}", lines[i + 1]):
            header, rows, i = split(lines[i]), [], i + 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(split(lines[i]))
                i += 1
            for n, name in enumerate(header):
                yield name.replace("*", ""), [row[n] for row in rows if n < len(row)]
        else:
            i += 1


def report_gaps(number, text, scale):
    min_words, min_rows, min_diagrams, sections = REPORTS[number]
    gaps, name = [], f"report {number:02d}"
    if not text.strip():
        return [f"{name}: missing"]
    parts = re.split(r"^## +", without_fences(text), flags=re.M)[1:]
    titles = [part.splitlines()[0].lower() for part in parts if part.strip()]
    for wanted in sections:
        if not any(option in title for option in wanted.split("|") for title in titles):
            gaps.append(f"{name}: no '## ' section for \"{wanted.split('|')[0]}\"")
    if number != 6 and "not assessed" not in text.lower():
        gaps.append(f"{name}: does not say what was not assessed")
    for found, minimum, what in (
        (words(without_fences(text)), round(min_words * scale), "words"),
        (sum(1 for line in text.splitlines() if line.startswith("|") and not re.match(r"^\|\s*:?-{2,}", line)),
         round(min_rows * scale), "table rows"),
        (len(re.findall(r"^```mermaid", text, flags=re.M)), min(min_diagrams, max(1, round(min_diagrams * scale))), "diagrams"),
    ):
        if found < minimum:
            gaps.append(f"{name}: {found} {what}, expected at least {minimum}; collect more evidence for its sections")
    for column, cells in table_cells(text):
        if not column.lower().startswith(DETAIL_COLUMNS):
            continue
        pointers = [c for c in cells if POINTER.match(c)]
        if pointers:
            gaps.append(f"{name}: column '{column}' holds {len(pointers)} placeholder cells like \"{pointers[0]}\"")
            continue
        top = max(set(cells), key=cells.count) if cells else ""
        if words(top) and cells.count(top) >= 5 and cells.count(top) * 2 > len(cells):
            gaps.append(f"{name}: column '{column}' repeats \"{top[:50]}\" in {cells.count(top)} of {len(cells)} rows")
    return gaps


def wiki_gaps(folder, business):
    base = folder / "evidence" / "wiki-business"
    source = json.loads((base / "source.json").read_text(encoding="utf-8")) if (base / "source.json").is_file() else {}
    if source.get("unavailable"):
        return []  # the project has no Business wiki; the reason is on record
    if business.get("mode") != "wiki":
        return ["business wiki: evidence/wiki-business/ has no export (Step 2 of the playbook)"]
    gaps = []
    if not (business.get("overview") or {}).get("sections"):
        gaps.append("business wiki: overview.json is missing or empty")
    if not business.get("glossary"):
        gaps.append("business wiki: no glossary terms")
    missing = (business.get("source") or {}).get("missingPages") or 0
    if missing and not source.get("missingPagesReason"):
        gaps.append(f"business wiki: the tree lists {missing} more pages than were saved; find them through page links and "
                    "search_wiki, or record \"missingPagesReason\" in source.json")
    pages = [p for area in business.get("areas") or [] for p in [area, *(area.get("parts") or [])]]
    if not pages:
        gaps.append("business wiki: no business areas")
    thin = [p.get("title", "?") for p in pages if words(" ".join(s.get("text", "") for s in p.get("sections") or [])) < MIN_WIKI_WORDS]
    if thin:
        gaps.append(f"business wiki: {len(thin)} of {len(pages)} pages have no explanation text (page not saved?): {', '.join(thin[:5])}")
    return gaps


def plan_gaps(data):
    gaps = []
    waves, burndown, options = data.get("waves") or [], data.get("riskBurndown") or [], data.get("options") or []
    if len(waves) < 2:
        gaps.append("report 09: fewer than 2 execution waves were read from section 6")
    for wave in waves:
        name = wave.get("name", "?")
        if not re.match(r"Wave \d+ [—–-] \S", name):
            gaps.append(f"report 09: wave \"{name[:50]}\" must be named \"Wave N — short name\"")
        if not (wave.get("barriers") or wave.get("closes")):
            gaps.append(f"report 09: wave \"{name[:50]}\" lists no barriers (B-NN)")
        if not wave.get("gate"):
            gaps.append(f"report 09: wave \"{name[:50]}\" has no gate")
    if len(burndown) < 3 or burndown[-1]["val"] >= burndown[0]["val"]:
        gaps.append("risk burn-down: no falling curve; report 06 Evidence cells must name the R-/L-/I-/BL- IDs each barrier resolves")
    if len(options) < 2:
        gaps.append("report 09: fewer than 2 options were read")
    if sum(1 for o in options if o.get("recommended")) != 1:
        gaps.append("report 09: write \"We recommend Option <letter>\" once, for exactly one option")
    for option in options:
        missing = [a for a in AXES if a not in (option.get("scores") or {})]
        if missing:
            gaps.append(f"report 09: option {option.get('id')} has no score for {', '.join(missing)}; use the section 3 table layout")
    business = data.get("businessOverview") or {}
    for key, minimum, where in (("handoffs", 1, "section 2 Upstream/Downstream"), ("flows", 3, "section 5"),
                                ("preservation", 1, "section 9")):
        if len(business.get(key) or []) < minimum:
            gaps.append(f"report 01: {len(business.get(key) or [])} {key} read from {where}, expected at least {minimum}")
    if data.get("findings") and not data.get("fixFirst"):
        gaps.append("report 10: no rows read from the fix-first shortlist")
    return gaps


def find_gaps(folder, data):
    folder = Path(folder)
    apps = len(data.get("applications") or []) or 1
    scale = min(1.0, (apps + 1) / 4)
    gaps = []
    for number in REPORTS:
        path = next(iter(sorted((folder / "technical").glob(f"{number:02d}-*.md"))), None)
        gaps += report_gaps(number, path.read_text(encoding="utf-8") if path else "", scale)
    return gaps + wiki_gaps(folder, data.get("businessOverview") or {}) + plan_gaps(data)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    data_path = folder / "viewer-data.json"
    if not data_path.is_file():
        sys.exit(f"Missing {data_path}; run build_viewer_data.py first")
    gaps = find_gaps(folder, json.loads(data_path.read_text(encoding="utf-8")))
    for gap in gaps:
        print(f"gap: {gap}")
    print(f"{len(gaps)} gaps" if gaps else "complete: no gaps found")
    sys.exit(1 if gaps else 0)


if __name__ == "__main__":
    main()
