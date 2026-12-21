"""Build the assessment report viewer: one self-contained HTML page.

Usage:
    python -I build_viewer.py <assessment-folder> [--out <file.html>] [--offline] [--draft]

Reads <assessment-folder>/viewer-data.json (see SKILL.md, Part 7), embeds the Markdown of
each report listed there (its "file", relative to the folder), and writes the page next to the
data as viewer/<Client>-assessment.html unless --out is given.

--offline also embeds the diagram library (Mermaid, pinned version and checksum) so diagrams draw
with no internet connection. It is downloaded once into assets/vendor/ and reused.

The build stops when check_assessment.py finds a gap. --draft builds anyway and marks the page as incomplete.
"""

import argparse
import base64
import hashlib
import json
import re
import sys
import urllib.request
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
# "python -I" leaves the script's own folder off the import path.
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from check_assessment import find_gaps  # noqa: E402

TEMPLATE = SKILL_DIR / "assets" / "viewer-template.html"
PLACEHOLDER = "/*__ASSESSMENT_DATA__*/null"
MERMAID_PLACEHOLDER = "/*__MERMAID_B64__*/null"
MERMAID_URL = "https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js"
MERMAID_SHA256 = "a43bc1afd446f9c4cc66ac5dd45d02e8d65e26fc5344ec0ef787f88d6ddb6f9e"
MERMAID_CACHE = SKILL_DIR / "assets" / "vendor" / "mermaid-11.4.1.min.js"
SEVERITIES = {"critical", "high", "medium", "low"}
STATUSES = {"ready", "signoff", "in-progress", "not-started"}
IMPACTS = {"blocks", "complicates", "cosmetic"}
TIERS = {"S", "M", "L", "XL"}
# The team-only section of report 10 (SKILL.md, "Private risks"); never put on the page.
INTERNAL_TITLE = "internal to our team"


def load_data(folder: Path) -> dict:
    data_path = folder / "viewer-data.json"
    if not data_path.is_file():
        sys.exit(f"Missing {data_path}")
    data = json.loads(data_path.read_text(encoding="utf-8"))
    if not data.get("client"):
        sys.exit("viewer-data.json needs a 'client'")
    if "overviewInsights" in data and data["overviewInsights"] is not None:
        insights = data["overviewInsights"]
        if not isinstance(insights, dict):
            sys.exit("viewer-data.json overviewInsights must be an object keyed by report number")
        report_numbers = {str(int(r["number"])) for r in data.get("reports", [])}
        supported = {"composition", "flow", "graph", "layers", "matrix", "facts"}
        for key, model in insights.items():
            if key not in report_numbers or not isinstance(model, dict):
                sys.exit(f"Invalid overview insight report: {key}")
            if model.get("type") not in supported or not model.get("source"):
                sys.exit(f"Overview insight {key} needs a supported type and report source")
            for field in ("rows", "steps", "nodes", "edges"):
                if field in model and (not isinstance(model[field], list) or not all(isinstance(row, dict) for row in model[field])):
                    sys.exit(f"Overview insight {key}: {field} must be an array of objects")
            if model["type"] == "composition":
                for row in model.get("rows", []):
                    value = row.get("value")
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < float("inf"):
                        sys.exit(f"Overview insight {key}: composition counts must be finite and nonnegative")
            if model["type"] == "graph":
                nodes = model.get("nodes", [])
                ids = [str(n.get("id", "")) for n in nodes]
                if len(nodes) > 8 or len(ids) != len(set(ids)) or any(not value for value in ids):
                    sys.exit(f"Overview insight {key}: use at most eight nodes with unique IDs")
                if any(str(e.get("from")) not in ids or str(e.get("to")) not in ids for e in model.get("edges", [])):
                    sys.exit(f"Overview insight {key}: graph edge has an unknown endpoint")
    return data


def without_internal(markdown: str) -> str:
    """The report without its team-only section, so a shared page cannot carry risks the client may not see.

    The section runs to the next heading of its own level or above. Headings inside a code fence do not
    count: ending there would put the rest of the section on the page.
    """
    kept, hidden_level, fence = [], 0, ""
    for line in markdown.splitlines(keepends=True):
        mark = re.match(r"\s*(```+|~~~+)", line)
        if mark and (not fence or mark.group(1).startswith(fence)):
            fence = "" if fence else mark.group(1)
        heading = None if fence or mark else re.match(r"(#{1,6})\s+(.*)", line)
        if heading:
            level = len(heading.group(1))
            if INTERNAL_TITLE in heading.group(2).lower():
                hidden_level = hidden_level or level
            elif level <= hidden_level:
                hidden_level = 0
        if not hidden_level:
            kept.append(line)
    return "".join(kept)


def attach_reports(data: dict, folder: Path, warnings: list) -> None:
    for report in data.get("reports", []):
        if report.get("status") not in STATUSES:
            report["status"] = "not-started"
        file_name = report.get("file")
        if not file_name:
            continue
        path = (folder / file_name).resolve()
        if folder.resolve() not in path.parents:
            warnings.append(f"report {report.get('number')}: file outside the folder, skipped")
            continue
        if path.is_file():
            report["markdown"] = without_internal(path.read_text(encoding="utf-8"))
        else:
            warnings.append(f"report {report.get('number')}: {file_name} not found")


def check_risks(data: dict, warnings: list) -> None:
    issues = data.get("issues") or {}
    items = (
        data.get("risks", [])
        + issues.get("confirmed", [])
        + issues.get("leads", [])
        + issues.get("businessBugs", [])
        + data.get("findings", [])
    )
    for item in items:
        level = str(item.get("severity", "")).lower()
        if level not in SEVERITIES:
            warnings.append(f"{item.get('id')}: unknown severity '{item.get('severity')}'")

    known_ids = {
        x.get("id")
        for x in (
            data.get("risks", [])
            + data.get("findings", [])
            + data.get("barriers", [])
            + issues.get("confirmed", [])
            + issues.get("leads", [])
            + issues.get("businessBugs", [])
        )
        if x.get("id")
    }
    for item in issues.get("leads", []) + data.get("fixFirst", []):
        linked = item.get("risk") if "risk" in item else item.get("id")
        if linked and linked not in known_ids:
            warnings.append(f"{item.get('id')}: links to {linked}, which is not in the register")
    for rec in data.get("recommendations", []):
        for cid in rec.get("closes", []):
            if cid and cid not in known_ids:
                warnings.append(f"recommendation {rec.get('id')}: closes {cid}, which is not in findings/barriers")

    for barrier in data.get("barriers", []):
        if barrier.get("impact") not in IMPACTS:
            warnings.append(f"barrier {barrier.get('id')}: unknown impact '{barrier.get('impact')}'")
        has_tier = barrier.get("tier") in TIERS and isinstance(barrier.get("weight"), (int, float))
        has_legacy = isinstance(barrier.get("low"), (int, float)) and isinstance(barrier.get("high"), (int, float))
        if not (has_tier or has_legacy):
            warnings.append(f"barrier {barrier.get('id')}: needs a complexity tier (S/M/L/XL) + weight or numeric low/high")


def mermaid_bytes() -> bytes:
    """The pinned diagram library, from the cache or downloaded once; refused if the checksum differs."""
    if MERMAID_CACHE.is_file():
        content = MERMAID_CACHE.read_bytes()
    else:
        with urllib.request.urlopen(MERMAID_URL, timeout=60) as response:
            content = response.read()
    if hashlib.sha256(content).hexdigest() != MERMAID_SHA256:
        sys.exit("Diagram library checksum mismatch; refusing to embed it")
    if not MERMAID_CACHE.is_file():
        MERMAID_CACHE.parent.mkdir(parents=True, exist_ok=True)
        MERMAID_CACHE.write_bytes(content)
    return content


def embed(data: dict, offline: bool) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template or MERMAID_PLACEHOLDER not in template:
        sys.exit("Template placeholder not found")
    payload = json.dumps(data, ensure_ascii=False)
    payload = payload.replace("</", "<\\/").replace("<!--", "<\\!--")
    page = template.replace(PLACEHOLDER, payload)
    if offline:
        encoded = base64.b64encode(mermaid_bytes()).decode("ascii")
        page = page.replace(MERMAID_PLACEHOLDER, json.dumps(encoded))
    return page


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder")
    parser.add_argument("--out")
    parser.add_argument("--offline", action="store_true", help="embed the diagram library")
    parser.add_argument("--draft", action="store_true", help="build even when the completeness check finds gaps")
    args = parser.parse_args()

    folder = Path(args.folder)
    data = load_data(folder)
    gaps = find_gaps(folder, data)
    for gap in gaps:
        print(f"gap: {gap}")
    if gaps and not args.draft:
        sys.exit(f"{len(gaps)} gaps: not built. Fix them, or use --draft for a page marked as incomplete.")
    if gaps:
        data["status"] = f"Incomplete draft, {len(gaps)} gaps"
    warnings: list = []
    attach_reports(data, folder, warnings)
    check_risks(data, warnings)

    slug = re.sub(r"[^A-Za-z0-9]+", "_", data["client"]).strip("_") or "Client"
    out = Path(args.out) if args.out else folder / "viewer" / f"{slug}-assessment.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(embed(data, args.offline), encoding="utf-8")

    for warning in warnings:
        print(f"warning: {warning}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
