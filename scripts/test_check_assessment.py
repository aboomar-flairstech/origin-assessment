"""Checks for the burn-down, the wave and wiki readers, and the completeness gate.

Usage:
    python -I test_check_assessment.py
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_viewer_data as data  # noqa: E402
import check_assessment as gate  # noqa: E402

BARRIERS = """## 3. Barriers

| ID | Barrier | Severity | Complexity | Confidence | Evidence |
|---|---|---|---|---|---|
| B-01 | Old pages | blocks | Tier XL | Confirmed | 40 files (R-01) |
| B-02 | Sign-in | blocks | Tier L | Confirmed | 3 services (I-01–I-02) |
"""
WAVES = """## 4. Scope derivation

| Wave | Barriers |
|---|---|
| Wave 1 | B-01 |

## 6. Recommendation and sequencing

| Priority | Option / wave | Effort | Gate | Barriers |
|---|---|---|---|---|
| 1 | Wave 0 — protect | Tier M | Sign-in checked | B-02 |
| 2 | Wave 1 — move the pages | Tier XL | No old page left | B-01 |

## 7. More

| Wave | Barriers |
|---|---|
| Wave 0 | B-02 |
"""


def finding(fid, severity):
    return {"id": fid, "severity": severity, "linkedIds": []}


def check_ids():
    assert data.ids_in("I-01–I-03, I-09", "I") == ["I-01", "I-02", "I-03", "I-09"]
    assert data.ids_in("`B-04`, B-09 and BL-02", "B") == ["B-04", "B-09"]
    assert data.ids_in("B-01 - 3 files", "B") == ["B-01"]


def check_burndown():
    waves, barriers = data.read_waves(WAVES), data.read_barriers(BARRIERS)
    assert {w["name"]: w["barriers"] for w in waves} == {"Wave 0 — protect": ["B-02"], "Wave 1 — move the pages": ["B-01"]}, waves
    waves.sort(key=lambda w: w["label"])
    findings = [finding("I-01", "high"), finding("I-02", "low"), finding("R-01", "critical"), finding("R-02", "medium")]
    curve = data.burndown_from_barriers(findings, [], barriers, waves)
    assert [p["val"] for p in curve] == [100, 60, 20], curve
    unlinked = [{**b, "items": []} for b in barriers]
    assert data.burndown_from_barriers(findings, [], unlinked, waves) is None, "a curve without links is invented"


def check_wiki(folder):
    base = folder / "evidence" / "wiki-business"
    (base / "pages").mkdir(parents=True)
    page = lambda pid, title, feature, text: {
        "pageId": pid, "pageKey": f"part:{pid}", "title": title, "featureId": feature,
        "sections": [{"key": "a", "title": "What it does", "markdown": {"text": text}}],
    }
    node = lambda key, pid, title, feature, parent=None: {
        "nodeKey": key, "parentNodeKey": parent, "track": "BUSINESS", "title": title, "pageId": pid, "featureId": feature}
    root = {
        "overviewPageId": "ov", "coverage": {"signalCoverage": {"assigned": 10, "covered": 9}},
        "nodes": {"items": [node("frame:overview", "ov", "Overview", None), node("feature:f1", "p1", "Billing", "f1"),
                            node("part:1", "p2", "Invoices", "f1", "feature:f1")], "truncated": True, "totalCount": 5},
    }
    long = "Invoices are approved by a manager. " * 12
    for name, body in (("wiki-root", root), ("overview", page("ov", "Overview", None, long)),
                       ("pages/p1", page("p1", "Billing", "f1", long)), ("pages/p2", page("p2", "Invoices", "f1", long)),
                       ("pages/p3", page("p3", "Refunds", "f1", "Short."))):
        (base / f"{name}.json").write_text(json.dumps(body), encoding="utf-8")
    business = data.read_business_overview(folder)
    assert [a["title"] for a in business["areas"]] == ["Billing"]
    assert [p["title"] for p in business["areas"][0]["parts"]] == ["Invoices", "Refunds"], "a page the tree cut is lost"
    assert business["source"]["coverage"]["explained"] == 9 and business["source"]["missingPages"] == 1
    gaps = " ".join(gate.wiki_gaps(folder, business))
    assert "1 more pages" in gaps and "Refunds" in gaps, gaps


def check_gate(folder):
    gaps = gate.report_gaps(11, "| ID | Impact |\n|---|---|\n| I-01 | See scan issue |\n", 1.0)
    assert any("placeholder" in g for g in gaps) and any("exposure check" in g for g in gaps)
    assert gate.wiki_gaps(folder / "empty", {"mode": "report01"})
    assert any("falling curve" in g for g in gate.plan_gaps({}))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check_ids()
        check_burndown()
        check_wiki(Path(temp))
        check_gate(Path(temp))
    print("ok")
