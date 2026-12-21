"""Write viewer-data.json from the finished technical reports and the Origin snapshot.

Usage:
    python -I build_viewer_data.py <assessment-folder>

Every value on the dashboard is read automatically from Markdown tables/sections or
evidence/origin-snapshot.json (and optional evidence/wiki-business/). Nothing is typed in
by hand: change a report, run this again, and the page follows.
"""

import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
RANGE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*[–-]\s*(\d[\d,]*(?:\.\d+)?)")
SINGLE_NUM = re.compile(r"^\s*[~≈]?\s*(\d[\d,]*(?:\.\d+)?)")
SEVERITIES = ("critical", "high", "medium", "low")
TIERS = ("S", "M", "L", "XL")
TIER_WEIGHTS = {"S": 2, "M": 6, "L": 16, "XL": 36}
WARNINGS = []
# A sentence about a limit of Origin's own tools is for the team, not the client's dashboard
# (SKILL.md Part 7): it stays in the technical report and the findings log.
ORIGIN_GAP = re.compile(r"[^.]*\b(?:the connector|on the connector|Origin's tools?)\b[^.]*\.?\s*", re.I)

HEADCOUNT_RE = re.compile(r",?\s*(?:with|using|assuming)?\s*\b\d+\s*(?:devs?|developers?|engineers?)\b", re.I)
UNIT_JARGON_RE = re.compile(
    r"\b(?:dev|developer|man)-days?\b|\bperson-months?\b|\bstory\s*points?\b", re.I
)
TIER_RE = re.compile(r"\bTier\s*(XL|S|M|L)\b|^(XL|S|M|L)\b", re.I)
TIMELINE_PHRASE_RE = re.compile(
    r"(?:[~≈]?\s*\d[\d,]*(?:\.\d+)?(?:\s*[–-]\s*\d[\d,]*(?:\.\d+)?)?\s*"
    r"(?:hours?|hrs?|days?|weeks?|wks?|months?|mos?)|[~≈]?\s*few\s+(?:hours|days|weeks))",
    re.I,
)


def warn(message):
    WARNINGS.append(message)


# ---------- Markdown helpers ----------------------------------------------------------------------

def plain(text):
    return re.sub(r"\*\*|`|\*", "", str(text or "")).strip()


def cap(text):
    text = plain(text)
    return text[:1].upper() + text[1:] if text else ""


def first_word(text):
    match = re.search(r"[A-Za-z]+", plain(text))
    return match.group(0) if match else ""


def num(text):
    return float(str(text).replace(",", ""))


def round_half_up(value):
    return int(value + 0.5)


def client_safe(text):
    return ORIGIN_GAP.sub("", str(text or "")).strip()


def first_range(text):
    match = RANGE.search(plain(text))
    return (num(match.group(1)), num(match.group(2))) if match else None


def strip_headcount_and_jargon(text):
    cleaned = HEADCOUNT_RE.sub("", plain(text))
    cleaned = UNIT_JARGON_RE.sub("", cleaned)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;·-")
    return cleaned


def parse_sizing(text, fallback_calendar=""):
    """Extract capacity-independent Complexity Tier (S/M/L/XL), rough timeline window, and weight.

    Supports modern Tier/Timeline strings as well as legacy numeric dev-day / developer-count strings.
    """
    raw = plain(text)
    tier_match = TIER_RE.search(raw)
    explicit_tier = (tier_match.group(1) or tier_match.group(2)).upper() if tier_match else None

    cleaned = strip_headcount_and_jargon(raw)
    cleaned_cal = strip_headcount_and_jargon(fallback_calendar)

    # Do not confuse "5 developers" (already stripped) or "dev-days" (already stripped) with timeline phrases.
    phrase_match = TIMELINE_PHRASE_RE.search(cleaned) or TIMELINE_PHRASE_RE.search(cleaned_cal)
    explicit_time = phrase_match.group(0).strip() if phrase_match else ""
    if explicit_time and not explicit_time.startswith("~") and not re.match(r"^(?:few|<|>)", explicit_time, re.I):
        explicit_time = "~" + explicit_time

    rng = first_range(raw)
    lo, hi = rng if rng else (None, None)
    if lo is None:
        m1 = SINGLE_NUM.match(raw)
        if m1 and not explicit_tier and not explicit_time:
            lo = hi = num(m1.group(1))
        elif m1 and UNIT_JARGON_RE.search(raw):
            lo = hi = num(m1.group(1))

    # Derive tier & roughTime from numeric dev-days if explicit values are absent (backward compat)
    if explicit_tier in TIERS:
        tier = explicit_tier
    elif hi is not None:
        if hi <= 5:
            tier = "S"
        elif hi <= 18:
            tier = "M"
        elif hi <= 60:
            tier = "L"
        else:
            tier = "XL"
    elif explicit_time:
        low_t = explicit_time.lower()
        if "hour" in low_t or "day" in low_t:
            tier = "S"
        elif "week" in low_t or "wk" in low_t:
            m_w = RANGE.search(low_t) or SINGLE_NUM.search(low_t.lstrip("~"))
            max_w = num(m_w.group(2)) if m_w and m_w.lastindex and m_w.lastindex >= 2 else (num(m_w.group(1)) if m_w else 2)
            tier = "M" if max_w <= 3 else "L"
        elif "month" in low_t or "mo" in low_t:
            m_m = RANGE.search(low_t) or SINGLE_NUM.search(low_t.lstrip("~"))
            max_m = num(m_m.group(2)) if m_m and m_m.lastindex and m_m.lastindex >= 2 else (num(m_m.group(1)) if m_m else 2)
            tier = "L" if max_m <= 2.5 else "XL"
        else:
            tier = "M"
    else:
        tier = "M"

    if explicit_time:
        rough_time = explicit_time
    elif hi is not None:
        if hi <= 5:
            a, b = int(round(lo)), int(round(hi))
            rough_time = f"~{a}–{b} days" if a != b else ("~few days" if a <= 1 else f"~{a} days")
        elif hi <= 18:
            rough_time = "~1–3 weeks"
        elif hi <= 60:
            rough_time = "~1–2 months"
        else:
            rough_time = cleaned_cal if cleaned_cal else "~3+ months"
    else:
        rough_time = {"S": "~few days", "M": "~1–3 weeks", "L": "~1–2 months", "XL": "~3+ months"}[tier]

    weight = round((lo + hi) / 2, 1) if (lo is not None and hi is not None) else TIER_WEIGHTS[tier]
    out = {"tier": tier, "roughTime": rough_time, "weight": weight}
    if lo is not None and hi is not None:
        out["low"] = lo
        out["high"] = hi
    return out


def tables(markdown):
    """Every pipe table in the document, with the nearest heading above it."""
    found, heading, lines = [], "", str(markdown or "").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("#"):
            heading = line.lstrip("#").strip()
        if line.startswith("|") and i + 1 < len(lines) and re.match(r"^\|\s*:?-{2,}", lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(dict(zip(header, cells)))
                i += 1
            found.append({"heading": heading, "header": header, "rows": rows})
            continue
        i += 1
    return found


def find_table_opt(markdown, *columns, where=""):
    for table in tables(markdown):
        if all(any(plain(h).lower().startswith(c.lower()) for h in table["header"]) for c in columns):
            if not where or where.lower() in table["heading"].lower():
                return table
    return None


def find_table(markdown, *columns, where=""):
    found = find_table_opt(markdown, *columns, where=where)
    if found is not None:
        return found
    warn(f"table with columns {columns} not found")
    return {"heading": "", "header": [], "rows": []}


def col(row, prefix):
    p = prefix.lower()
    for key, value in row.items():
        if plain(key).lower().startswith(p):
            return value
    return ""


def col_any(row, *prefixes):
    for p in prefixes:
        val = col(row, p)
        if val != "":
            return val
    return ""


def ids_in(text, *prefixes):
    """Every ID with one of these prefixes, in order, with ranges written out ("I-01–I-03" is three IDs)."""
    kind = "|".join(prefixes)
    found = []
    for m in re.finditer(rf"\b({kind})-(\d+)(?:\s*(?:[–—-]|to|through)\s*(?:\1)-(\d+))?\b", plain(text)):
        prefix, first, last = m.group(1), m.group(2), m.group(3) or m.group(2)
        stop = int(last) if int(first) <= int(last) <= int(first) + 500 else int(first)
        found.extend(f"{prefix}-{n:0{len(first)}d}" for n in range(int(first), stop + 1))
        if stop != int(last):
            found.append(f"{prefix}-{last}")
    return list(dict.fromkeys(found))


def section_opt(markdown, title):
    parts = re.split(r"^## ", str(markdown or ""), flags=re.M)
    t_low = title.lower()
    for part in parts:
        first_line = part.splitlines()[0].strip().lower() if part else ""
        if part.lower().startswith(t_low) or t_low in first_line:
            return part
    return ""


def section(markdown, title):
    found = section_opt(markdown, title)
    if found:
        return found
    warn(f"section '{title}' not found")
    return ""


def subsections(markdown_section):
    """Split a ## section into [(heading, body), ...] by ### headings."""
    parts = re.split(r"^###\s+", str(markdown_section or ""), flags=re.M)
    out = []
    for p in parts[1:]:
        lines = p.splitlines()
        title = plain(lines[0]) if lines else ""
        body = "\n".join(lines[1:]).strip()
        out.append((title, body))
    return out


def header_field(markdown, name):
    match = re.search(rf"^[-*\s]*\**{name}:?\**:?\s*(.+)$", str(markdown or "")[:1000], flags=re.M | re.I)
    return plain(match.group(1)) if match else ""


# ---------- Classifications (extensible domains, lifecycle, impact axis) ----------------------------

def domain_of(category, title="", fallback="Technical & Correctness"):
    """Map a risk/issue category into a clean, extensible Domain pillar."""
    raw = plain(category)
    main = re.split(r"\s*[/—-]\s*", raw.strip(), maxsplit=1)[0].strip() if raw else ""
    probe = f"{main} {raw} {title}".lower()
    main_l = main.lower()

    if any(k in main_l for k in ("security", "auth", "access", "injection", "secret", "crypto", "xss", "csrf", "cors")):
        return "Security"
    if any(k in main_l for k in ("business", "domain", "pricing", "calculation", "workflow", "pedagogy")):
        return "Business Logic"
    if any(k in main_l for k in ("correctness", "data loss", "bug", "concurrency", "reliability", "maintainability", "dead")):
        return "Technical & Correctness"
    if any(k in main_l for k in ("architecture", "modernization", "compatibility", "framework", "platform", "coupling", "eol", "data model", "storage")):
        return "Architecture & Platform"
    if any(k in main_l for k in ("delivery", "ops", "ci", "cd", "testing", "test", "deployment", "guardrail", "quality", "release")):
        return "Delivery & Ops"
    if any(k in main_l for k in ("performance", "latency", "scalability", "memory", "query")):
        return "Performance"

    if main and main_l not in ("general", "other", "misc"):
        # Extensible: future domains like "Compliance", "Accessibility", "Observability" surface automatically!
        return cap(main)
    if any(k in probe for k in ("sql injection", "xss", "csrf", "unauthorized", "unauthenticated", "secret", "password")):
        return "Security"
    return fallback


def kind_of(category):
    """Legacy Risk Register kind ('business' vs 'technical') for backward compatibility."""
    main = re.split(r"\s*[/—-]\s*", str(category or "").strip(), maxsplit=1)[0].lower()
    return "business" if main in {"correctness", "data loss", "data", "business", "business logic"} else "technical"


def lifecycle_of(tag, category="", status=""):
    blob = f"{tag} {category}".lower()
    if any(k in blob for k in ("runtime", "live", "production", "injection", "access control", "secrets")):
        return "Live Production"
    if any(k in blob for k in ("modernization", "upgrade", "compatibility", "eol", "framework", "coupling")):
        return "Blocks Upgrade"
    if status == "Confirmed":
        return "Live Production"
    return "Delivery Friction"


def impact_axis_of(domain, category=""):
    cat_l = str(category or "").lower()
    if domain == "Security":
        return "Security & Access"
    if domain == "Business Logic" or any(k in cat_l for k in ("data loss", "financial", "billing", "invoice", "calculation")):
        return "Financial / Data Integrity"
    if domain == "Architecture & Platform":
        return "Platform Lifecycle"
    return "Operational Stability"


def app_of(text):
    text = plain(text).lower()
    if not text:
        return "Cross-App"
    if text.startswith("both") or "whole" in text or "estate" in text or "all" in text or "cross" in text:
        return "Cross-App"
    match = re.match(r"[\w.-]+", text)
    return match.group(0) if match else text


# ---------- one reader per source ------------------------------------------------------------------

def read_reports(folder):
    reports = {}
    for path in sorted((folder / "technical").glob("[0-1][0-9]-*.md")):
        reports[int(path.name[:2])] = {"path": path, "text": path.read_text(encoding="utf-8")}
    for number in range(1, 12):
        if number not in reports:
            warn(f"report {number:02d} not found in technical/")
    return reports


def read_risks(text):
    risks = []
    tbl = find_table_opt(text, "ID", "Risk", "App", "Category", "Severity")
    if tbl is None:
        warn("table with columns ('ID', 'Risk', 'App', 'Category', 'Severity') not found")
        return risks
    for row in tbl["rows"]:
        rid = plain(col(row, "ID"))
        if not re.match(r"R-\d+", rid):
            continue
        sources = plain(col(row, "Sources"))
        category = plain(col(row, "Category"))
        title = plain(col(row, "Risk"))
        tag = plain(col(row, "Tag"))
        eff_raw = plain(col_any(row, "Effort", "Complexity", "Size", "Timeline"))
        sizing = parse_sizing(eff_raw)
        domain = domain_of(category, title)
        risks.append({
            "id": rid,
            "title": title,
            "app": app_of(col(row, "App")),
            "appDetail": plain(col(row, "App")),
            "category": category,
            "kind": kind_of(category),
            "domain": domain,
            "lifecycle": lifecycle_of(tag, category),
            "impactAxis": impact_axis_of(domain, category),
            "severity": first_word(col(row, "Severity")).lower() or "medium",
            "tag": tag,
            "confidence": first_word(col(row, "Confidence")) or "Confirmed",
            "evidence": client_safe(col(row, "Evidence")),
            "remediation": client_safe(col(row, "Remediation")),
            "effort": eff_raw,
            "tier": sizing["tier"],
            "roughTime": sizing["roughTime"],
            "weight": sizing["weight"],
            "sources": sources,
            "leads": sorted(set(re.findall(r"L-\d+", sources + " " + col(row, "Evidence")))),
            "report": 10,
        })
    return risks


def read_fix_first(text, risks):
    by_id = {r["id"]: r for r in risks}
    out = []
    tbl = find_table_opt(text, "Rank", "ID", "Risk")
    if tbl is None:
        return out
    for row in tbl["rows"]:
        rid = plain(col(row, "ID"))
        risk = by_id.get(rid, {})
        eff_raw = plain(col_any(row, "Effort", "Complexity", "Size", "Timeline")) or risk.get("effort", "")
        sizing = parse_sizing(eff_raw)
        out.append({
            "rank": int(re.sub(r"\D", "", plain(col(row, "Rank"))) or len(out) + 1),
            "id": rid,
            "title": plain(col(row, "Risk")),
            "severity": risk.get("severity", "high"),
            "confidence": risk.get("confidence", "Confirmed"),
            "why": plain(col(row, "Why")),
            "effort": eff_raw,
            "tier": sizing["tier"],
            "roughTime": sizing["roughTime"],
            "app": risk.get("app", ""),
            "report": 10,
        })
    return out


def read_confirmed_issues(text, risks):
    """Extract Report 11 §2 confirmed issues table (distinct from Lead tables)."""
    confirmed = []
    for table in tables(text):
        headers = [plain(h).lower() for h in table["header"]]
        if "lead" in headers or "business" in table["heading"].lower():
            continue
        has_id = any(h.startswith("id") for h in headers)
        has_sev = any(h.startswith("severity") for h in headers)
        has_title = any(h.startswith(("title", "issue", "bug")) for h in headers)
        if not (has_id and has_sev and has_title):
            continue
        for row in table["rows"]:
            iid = plain(col(row, "ID"))
            if not iid or iid.lower() in ("total", "none"):
                continue
            title = plain(col_any(row, "Title", "Issue", "Bug"))
            category = plain(col(row, "Category"))
            domain = domain_of(category, title, fallback="Security")
            eff_raw = plain(col_any(row, "Effort", "Complexity", "Size", "Timeline"))
            sizing = parse_sizing(eff_raw)
            loc = plain(col_any(row, "Location", "Handler", "File"))
            impact = plain(col(row, "Impact"))
            fix = plain(col_any(row, "Fix", "Remediation"))
            linked = [r["id"] for r in risks if iid in r.get("evidence", "") or iid in r.get("sources", "")]
            confirmed.append({
                "id": iid,
                "title": title,
                "app": app_of(col(row, "App")),
                "appDetail": plain(col(row, "App")),
                "severity": first_word(col(row, "Severity")).lower() or "high",
                "kind": "security" if domain == "Security" else "correctness",
                "domain": domain,
                "category": category or domain,
                "lifecycle": "Live Production",
                "impactAxis": impact_axis_of(domain, category),
                "location": loc,
                "impact": impact,
                "remediation": fix,
                "effort": eff_raw,
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "weight": sizing["weight"],
                "confidence": "Confirmed",
                "risk": linked[0] if linked else None,
                "report": 11,
            })
    return confirmed


def read_business_bugs(text):
    """Support both structured Business Bug tables in Report 11 and legacy semicolon prose."""
    bugs = []
    tbl = (
        find_table_opt(text, "ID", "Bug", "Severity")
        or find_table_opt(text, "ID", "Title", "Severity", where="Business")
    )
    if tbl:
        for row in tbl["rows"]:
            bid = plain(col(row, "ID"))
            if not bid:
                continue
            title = plain(col_any(row, "Bug", "Title", "Issue"))
            eff_raw = plain(col_any(row, "Effort", "Complexity", "Size", "Timeline"))
            sizing = parse_sizing(eff_raw)
            bugs.append({
                "id": bid,
                "title": title,
                "app": app_of(col(row, "App")),
                "severity": first_word(col(row, "Severity")).lower() or "medium",
                "kind": "business",
                "domain": "Business Logic",
                "category": plain(col(row, "Category")) or "Business logic",
                "location": plain(col_any(row, "Location", "File")),
                "impact": plain(col(row, "Impact")),
                "remediation": plain(col_any(row, "Fix", "Remediation")),
                "effort": eff_raw,
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "weight": sizing["weight"],
                "confidence": first_word(col(row, "Confidence")) or "Lead",
                "report": 11,
            })
        return bugs

    match = re.search(r"none security-critical:(.*?)(?:The open|\n## )", str(text or ""), flags=re.S)
    if not match:
        return []
    for i, part in enumerate([p.strip(" .\n") for p in match.group(1).split(";") if p.strip(" .\n")], 1):
        level = re.search(r"\((HIGH|MEDIUM|LOW|CRITICAL)[^)]*\)", part, re.I)
        sizing = parse_sizing("S")
        bugs.append({
            "id": f"BL-{i:02d}",
            "title": cap(re.sub(r"\s*\((HIGH|MEDIUM|LOW|CRITICAL)[^)]*\)", "", part, flags=re.I)),
            "app": "Cross-App",
            "severity": level.group(1).lower() if level else "low",
            "kind": "business",
            "domain": "Business Logic",
            "category": "Business logic",
            "effort": "",
            "tier": sizing["tier"],
            "roughTime": sizing["roughTime"],
            "weight": sizing["weight"],
            "confidence": "Lead",
            "report": 11,
        })
    return bugs


def read_issues(text, risks):
    leads = []
    for table in tables(text):
        if not any(plain(h) == "Lead" for h in table["header"]):
            continue
        kind = "security" if "ecurity" in table["heading"] else "correctness"
        for row in table["rows"]:
            lead_id = plain(col(row, "ID"))
            if not lead_id:
                continue
            linked = [r["id"] for r in risks if lead_id in r["leads"]]
            cat = plain(col(row, "Category"))
            title = plain(col(row, "Lead"))
            domain = "Security" if kind == "security" else domain_of(cat, title, fallback="Technical & Correctness")
            eff_raw = plain(col_any(row, "Effort", "Complexity", "Size", "Timeline"))
            sizing = parse_sizing(eff_raw)
            leads.append({
                "id": lead_id,
                "title": title,
                "app": app_of(col(row, "App")),
                "severity": first_word(col_any(row, "Candidate severity", "Severity")).lower() or "medium",
                "kind": kind,
                "domain": domain,
                "category": cat or domain,
                "location": plain(col_any(row, "Location", "File")),
                "remediation": plain(col_any(row, "Fix", "Remediation", "Next")),
                "effort": eff_raw,
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "weight": sizing["weight"],
                "risk": linked[0] if linked else None,
                "report": 11,
            })
    return {
        "scan": read_scan(text),
        "confirmed": read_confirmed_issues(text, risks),
        "leads": leads,
        "businessBugs": read_business_bugs(text),
    }


def read_scan(text):
    tbl = find_table_opt(text, "Measure", "Value")
    rows = tbl["rows"] if tbl else []
    if tbl is None and text:
        warn("table with columns ('Measure', 'Value') not found")

    def value(label):
        for r in rows:
            if plain(col(r, "Measure")).lower().startswith(label.lower()):
                m = re.match(r"\d+", plain(col(r, "Value")))
                if m:
                    return int(m.group(0))
        return None

    date = re.search(r"finished on (\d{4}-\d{2}-\d{2})", str(text or ""))
    scan = {
        "date": date.group(1) if date else "",
        "confirmed": value("Confirmed scan issues"),
        "needsInspection": value("Scan issues needing"),
        "unverified": value("Unverified"),
        "rejected": value("Candidates rejected"),
        "exportAwaited": "awaiting scan export" in header_field(text, "Status").lower(),
        "incomplete": any(
            plain(col(r, "Measure")).lower().startswith("scan completion")
            and re.search(r"did not complete|incomplete|re-run", plain(col(r, "Value")), re.I)
            for r in rows
        ),
    }
    if text and any(scan[k] is None for k in ("confirmed", "needsInspection", "unverified", "rejected")):
        warn("report 11: a scan count is missing from the summary table")
    for k in ("confirmed", "needsInspection", "unverified", "rejected"):
        if scan[k] is None:
            scan[k] = 0
    return scan


def grouped_risk_ids(risks, issues):
    """Register rows that only bundle leads which report 11 lists one by one (counting both would double them)."""
    listed = {l["id"] for l in issues.get("leads", [])}
    return {r["id"] for r in risks if len(r.get("leads", [])) > 1 and set(r["leads"]) <= listed}


def first_location(evidence):
    match = re.search(r"`([^`\s]+\.\w+:\d[^`]*)`", str(evidence or ""))
    return match.group(1) if match else ""


def build_unified_findings(risks, issues):
    """Merge Report 11 confirmed/leads/business bugs + Report 10 seeded risks into one extensible list."""
    findings = []
    covered_risk_ids = set()
    # Report 11 repeats register rows under the same ID. Keep one finding per ID: the register row,
    # with report 11's location and impact added to it.
    register_ids = {r["id"] for r in risks}
    detail = {x["id"]: x for x in issues.get("businessBugs", []) + issues.get("confirmed", []) if x["id"] in register_ids}

    for c in issues.get("confirmed", []):
        if c["id"] in register_ids:
            continue
        if c.get("risk"):
            covered_risk_ids.add(c["risk"])
        findings.append({
            "id": c["id"],
            "title": c["title"],
            "domain": c["domain"],
            "status": "Confirmed",
            "severity": c["severity"],
            "app": c["app"],
            "appDetail": c.get("appDetail", c["app"]),
            "category": c["category"],
            "tag": "Runtime",
            "lifecycle": c.get("lifecycle", "Live Production"),
            "impactAxis": c.get("impactAxis", impact_axis_of(c["domain"], c["category"])),
            "tier": c["tier"],
            "roughTime": c["roughTime"],
            "weight": c["weight"],
            "confidence": "Confirmed",
            "location": c.get("location", ""),
            "exposure": "Verified in security scan / code inspection",
            "impact": c.get("impact", ""),
            "evidence": f"Confirmed issue {c['id']} in Report 11.",
            "remediation": c.get("remediation", ""),
            "linkedIds": [c["risk"]] if c.get("risk") else [],
            "sources": "11",
            "report": 11,
        })

    for l in issues.get("leads", []):
        linked = [l["risk"]] if l.get("risk") else []
        findings.append({
            "id": l["id"],
            "title": l["title"],
            "domain": l["domain"],
            "status": "Lead",
            "severity": l["severity"],
            "app": l["app"],
            "appDetail": l["app"],
            "category": l["category"],
            "tag": "Runtime",
            "lifecycle": lifecycle_of("Runtime", l["category"], "Lead"),
            "impactAxis": impact_axis_of(l["domain"], l["category"]),
            "tier": l["tier"],
            "roughTime": l["roughTime"],
            "weight": l["weight"],
            "confidence": "Lead",
            "location": l.get("location", ""),
            "exposure": "Flagged for code verification",
            "impact": "",
            "evidence": f"Code-index / scan lead {l['id']} from Report 11 — needs inspection before confirming.",
            "remediation": l.get("remediation", "") or "Inspect handler/guards and remediate if confirmed.",
            "linkedIds": linked,
            "sources": "11",
            "report": 11,
        })

    for b in issues.get("businessBugs", []):
        if b["id"] in register_ids:
            continue
        findings.append({
            "id": b["id"],
            "title": b["title"],
            "domain": b.get("domain", "Business Logic"),
            "status": "Confirmed" if b.get("confidence") == "Confirmed" else "Lead",
            "severity": b["severity"],
            "app": b.get("app") or "Cross-App",
            "appDetail": b.get("app") or "Cross-App",
            "category": b.get("category", "Business logic"),
            "tag": "Business logic",
            "lifecycle": "Live Production",
            "impactAxis": "Financial / Data Integrity",
            "tier": b.get("tier", "S"),
            "roughTime": b.get("roughTime", "~few days"),
            "weight": b.get("weight", 2),
            "confidence": b.get("confidence", "Lead"),
            "location": b.get("location", ""),
            "exposure": "Business workflow behavior",
            "impact": b.get("impact", ""),
            "evidence": f"Business-logic item {b['id']} from Report 11.",
            "remediation": b.get("remediation", "") or "Verify rule with product owner and add contract test.",
            "linkedIds": [],
            "sources": "11",
            "report": 11,
        })

    grouped = grouped_risk_ids(risks, issues)
    for r in risks:
        if r["id"] in grouped:
            continue
        extra = detail.get(r["id"], {})
        location = extra.get("location") or first_location(r.get("evidence", ""))
        status = "Confirmed" if (r["id"] in covered_risk_ids or r["domain"] == "Security" and r.get("confidence") == "Confirmed" and "scan" in r.get("evidence", "").lower()) else (
            "Lead" if r.get("confidence") == "Lead" else "Seeded Risk"
        )
        findings.append({
            "id": r["id"],
            "title": r["title"],
            "domain": r["domain"],
            "status": status,
            "severity": r["severity"],
            "app": r["app"],
            "appDetail": r.get("appDetail", r["app"]),
            "category": r["category"],
            "tag": r.get("tag", ""),
            "lifecycle": r["lifecycle"],
            "impactAxis": r["impactAxis"],
            "tier": r["tier"],
            "roughTime": r["roughTime"],
            "weight": r["weight"],
            "confidence": r.get("confidence", "Confirmed"),
            "location": location,
            "exposure": r.get("tag", ""),
            "impact": extra.get("impact", ""),
            "evidence": r.get("evidence", ""),
            "remediation": r.get("remediation", ""),
            "linkedIds": list(r.get("leads", [])),
            "sources": r.get("sources", "10"),
            "report": 10,
        })

    return findings


def grouped_entries(risks, issues):
    """Drawer content for the bundled register rows, which are not counted as findings."""
    ids = grouped_risk_ids(risks, issues)
    return [{**r, "status": "Lead", "location": "", "impact": "", "linkedIds": r.get("leads", [])} for r in risks if r["id"] in ids]


# The ID kinds that count as findings (reports 10 and 11).
FINDING_IDS = ("R", "L", "I", "S", "BL")


def read_barriers(text):
    barriers = []
    for table in tables(text):
        if not any(plain(h).startswith("Barrier") for h in table["header"]):
            continue
        area = cap(re.sub(r"`[^`]*`|^\d+(\.\d+)*\s*|\s*[—-]\s*[\d.,–-]+\s*dev-days.*$", "", table["heading"]))
        for row in table["rows"]:
            bid = plain(col(row, "ID"))
            if not re.match(r"B-\d+", bid):
                continue
            eff_raw = plain(col_any(row, "Complexity", "Tier", "Timeline", "Effort"))
            sizing = parse_sizing(eff_raw)
            if not eff_raw:
                warn(f"report 06 {bid}: missing effort/complexity sizing")
                continue
            entry = {
                "id": bid,
                "title": plain(col(row, "Barrier")),
                "area": area or "Core Platform",
                "impact": first_word(col(row, "Severity")).lower() or "complicates",
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "weight": TIER_WEIGHTS[sizing["tier"]],  # the window mixes days and weeks, the tier does not
                "confidence": first_word(col(row, "Confidence")) or "Confirmed",
                "report": 6,
                "items": ids_in(col_any(row, "Evidence", "Scope evidence"), *FINDING_IDS),
            }
            if "low" in sizing and "high" in sizing:
                entry["low"] = sizing["low"]
                entry["high"] = sizing["high"]
            barriers.append(entry)
    return barriers


def read_options(text):
    plain_tbl = find_table_opt(text, "Option", "In plain words")
    plain_words = {plain(col(r, "Option")): r for r in (plain_tbl["rows"] if plain_tbl else [])}
    top_tbl = (
        find_table_opt(text, "Option", "Preliminary timeline")
        or find_table_opt(text, "Option", "Effort with delivery overhead", "Calendar")
        or find_table_opt(text, "Option", "Verdict")
    )
    if top_tbl is None and text:
        warn("report 09: options summary table not found")
    top = top_tbl["rows"] if top_tbl else []
    matrix = find_table_opt(text, "Axis") or {"header": [], "rows": []}
    recommended = re.search(r"recommend Option ([A-Z])\b", str(text or ""), re.I)
    letter_named = recommended.group(1).upper() if recommended else ""
    if not letter_named:
        by_verdict = [re.match(r"([A-Z])\b", plain(col(r, "Option"))) for r in top
                      if re.search(r"\brecommend", plain(col(r, "Verdict")), re.I)
                      and not re.search(r"\bnot\b", plain(col(r, "Verdict")), re.I)]
        letter_named = by_verdict[0].group(1) if len(by_verdict) == 1 and by_verdict[0] else ""
    axes = {"Effort": "effort", "Scope": "effort", "Risk": "risk", "Time": "time", "Reversibility": "reversibility", "5-year": "cost"}
    options = []
    for row in top:
        opt_col = plain(col(row, "Option"))
        label = re.match(r"([A-Z])\s*[—-]", opt_col) or re.match(r"^([A-Z])$", opt_col)
        letter = label.group(1) if label else ""
        if not letter or (plain_words and letter not in plain_words):
            continue
        cal_raw = plain(col_any(row, "Preliminary timeline", "Timeline", "Calendar"))
        eff_raw = plain(col_any(row, "Effort with delivery overhead", "Complexity", "Tier"))
        sizing = parse_sizing(eff_raw or cal_raw, fallback_calendar=cal_raw)
        column = next((h for h in matrix["header"] if plain(h).startswith(letter + " ") or plain(h) == letter), None)
        scores, reasons, composite = {}, {}, None
        for mrow in matrix["rows"]:
            ax_label, cell_text = plain(col(mrow, "Axis")), mrow.get(column, "") if column else ""
            bold = re.findall(r"\*\*(\d+(?:\.\d+)?)\*\*", cell_text) or re.findall(r"\b(\d+(?:\.\d+)?)\b", cell_text)
            for prefix, key in axes.items():
                if ax_label.startswith(prefix) and bold:
                    scores[key] = int(float(bold[0]))
                    reason = plain(re.sub(r"^\W*\d+(?:\.\d+)?(?:\s*/\s*5)?\W*", "", cell_text))
                    if reason:
                        reasons[key] = cap(reason)
            if ax_label.startswith("Composite") and bold:
                composite = float(bold[-1])
        words = plain_words.get(letter, {})
        summary = plain(col(words, "What it means")) or plain(col(row, "One line"))
        in_plain = plain(col(words, "In plain words")) or re.sub(r"^[A-Z]\s*[—-]\s*", "", opt_col)
        prelim_window = strip_headcount_and_jargon(cal_raw) or sizing["roughTime"]
        if prelim_window and not prelim_window.startswith("~") and re.match(r"^\d", prelim_window):
            prelim_window = "~" + prelim_window
        entry = {
            "id": letter,
            "name": f"{letter} — {in_plain}",
            "summary": summary,
            "recommended": letter_named == letter,
            "tier": sizing["tier"],
            "preliminaryWindow": prelim_window,
            "calendar": prelim_window,
            "debtRetired": plain(col(row, "Debt retired")) or "",
            "bestFit": plain(col(row, "Best fit")) or "",
            "scores": scores,
            "scoreReasons": reasons,
            "composite": composite,
        }
        if "low" in sizing and "high" in sizing:
            entry["low"] = sizing["low"]
            entry["high"] = sizing["high"]
        options.append(entry)
    return options


def read_waves(text):
    """Read documented execution waves from tables or explicitly named wave sections."""
    text = str(text or "")
    notes_tbl = find_table_opt(text, "Priority", "Step", "In plain words")
    notes = {plain(col(r, "Priority")): plain(col(r, "In plain words")) for r in (notes_tbl["rows"] if notes_tbl else [])}
    waves = []
    seen = set()
    def add(name, row, priority=""):
        name = plain(name)
        if not name or name.lower() in seen:
            return
        seen.add(name.lower())
        effort = plain(col_any(row, "Effort", "Complexity", "Tier", "Preliminary timeline", "Timeline", "Window"))
        sizing = parse_sizing(effort)
        gate = plain(col_any(row, "Decision gate", "Gate", "Exit criteria", "Acceptance"))
        note = notes.get(priority, "") or plain(col_any(row, "Deliverables", "Focus", "Note", "Description", "Step"))
        entry = {"name": name, "window": sizing["roughTime"] if effort else "", "tier": sizing["tier"] if effort else "",
                 "gate": gate, "note": note,
                 "barriers": ids_in(" ".join(str(v) for v in row.values()), "B"),
                 "closes": ids_in(" ".join(str(v) for v in row.values()), *FINDING_IDS)}
        numbered = re.match(r"((?:Wave|Phase|Stage)\s+\d+)\b", name, re.I)
        entry["label"] = numbered.group(1) if numbered else f"Wave {len(waves)}"
        same = next((w for w in waves if numbered and w["label"].lower() == entry["label"].lower()), None)
        if same:  # another table about a wave already read: take only what is still missing
            for key, value in entry.items():
                if value and (not same.get(key) or key == "name" and same["name"] == same["label"]):
                    same[key] = value
            return
        if effort and "low" in sizing and "high" in sizing:
            entry.update(low=sizing["low"], high=sizing["high"])
        waves.append(entry)
    for table in tables(text):
        headers = [plain(h).lower() for h in table["header"]]
        has_wave = any(h.startswith(("wave", "phase", "stage", "option / wave")) for h in headers)
        has_execution = any(h.startswith(("gate", "decision gate", "deliverable", "effort", "timeline", "barriers")) for h in headers)
        if not has_wave or not has_execution:
            continue
        for row in table["rows"]:
            name = col_any(row, "Option / wave", "Wave", "Phase", "Stage")
            add(name, row, plain(col(row, "Priority")))
    if waves:
        return waves
    # Only use explicit wave/phase headings in an execution section.
    execution = section_opt(text, "Recommendation and sequencing") or section_opt(text, "Execution") or section_opt(text, "Implementation")
    if not execution:
        return waves
    headings = list(re.finditer(r"^#{3,5}\s+((?:Wave|Phase|Stage)\s+\d+\b[^\n]*)", execution, re.I | re.M))
    for i, match in enumerate(headings):
        body = execution[match.end():headings[i+1].start() if i+1 < len(headings) else len(execution)]
        fields = {}
        for line in body.splitlines():
            line = re.sub(r"^\s*[-*]\s*", "", line).replace("**", "").strip()
            key, sep, value = line.partition(":")
            if sep:
                fields[key.strip()] = value.strip()
        add(match.group(1), fields)
    return waves


def read_plain_summary(text):
    words = section_opt(text, "In plain words")
    if not words and text:
        warn("section 'In plain words' not found")
    summary = re.search(r"\*\*Summary\.\*\*\s*(.+?)(?:\n\n|$)", words, flags=re.S)
    rec = re.search(r"\*\*Recommendation[^*]*\*\*\s*(.+?)\.\s*(.+?)(?:\n\n|$)", words, flags=re.S)
    needs_tbl = find_table_opt(words, "Item", "What we need")
    needs = [{"item": plain(col(r, "Item")), "needs": plain(col(r, "What we need"))} for r in (needs_tbl["rows"] if needs_tbl else [])]
    if text and (not summary or not rec):
        warn("report 09: the 'In plain words' summary or recommendation line is missing")
    clean = lambda m, g: " ".join(m.group(g).split()) if m else ""
    return clean(summary, 1), clean(rec, 1), clean(rec, 2), needs


def read_applications(snapshot, inventory_text):
    tbl = find_table_opt(inventory_text, "Application", "Stack")
    if tbl is None and inventory_text:
        warn("table with columns ('Application', 'Stack') not found")
    rows = {plain(col(r, "Application")): r for r in (tbl["rows"] if tbl else [])}
    apps = []
    repos = [r for r in snapshot.get("repositories", []) if r.get("kind") == "CODE"]
    for repo in repos:
        row = rows.get(repo["alias"])
        if not row:
            warn(f"report 02 has no portfolio row for {repo['alias']}")
            continue
        indexed = plain(col(row, "Indexed commit")).rstrip("…")
        if indexed and not repo.get("commitSha", "").startswith(indexed):
            warn(f"{repo['alias']}: report 02 was written at {indexed}, Origin is now at {repo['commitSha'][:12]}")
        stack = re.split(r"\s*\(", plain(col(row, "Stack")))[0]
        files_str = plain(col_any(row, "Files", "File count", "Size"))
        files_m = re.search(r"(\d[\d,]*)", files_str)
        apps.append({
            "name": repo["alias"],
            "stack": stack[:90],
            "role": re.split(r"[:.]\s", plain(col(row, "Role")))[0],
            "files": int(files_m.group(1).replace(",", "")) if files_m else None,
        })
    # Fallback when snapshot is missing/empty but report 02 has portfolio rows
    if not apps and tbl:
        for row in tbl["rows"]:
            name = plain(col(row, "Application"))
            if not name or name.lower() in ("total", "sum"):
                continue
            stack = re.split(r"\s*\(", plain(col(row, "Stack")))[0]
            files_str = plain(col_any(row, "Files", "File count", "Size"))
            files_m = re.search(r"(\d[\d,]*)", files_str)
            apps.append({
                "name": name,
                "stack": stack[:90],
                "role": re.split(r"[:.]\s", plain(col(row, "Role")))[0],
                "files": int(files_m.group(1).replace(",", "")) if files_m else None,
            })
    return apps


def read_purposes():
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    table = find_table(section(skill, "Report purposes"), "#", "Title", "Purpose")
    return {int(plain(r["#"])): (plain(r["Title"]), plain(r["Purpose"])) for r in table["rows"]}


def report_status(text, number):
    status = header_field(text, "Status").lower()
    if "awaiting" in status and "export" in status:
        return "in-progress"
    if "sign-off" in status or "delivery lead" in status:
        return "signoff"
    return "ready" if status else "not-started"


# ---------- Wiki & Report 01 Business Overview ----------------------------------------------------

WIKI_NAV_SECTIONS = {"children", "where-to-go-next", "mentioned-in"}
CELL = " | "


def resolve_wiki_route(candidates, link_map):
    if not link_map:
        return ""
    for c in candidates:
        if not c:
            continue
        key = str(c).strip()
        if key in link_map:
            return link_map[key]
        low = key.lower()
        if low in link_map:
            return link_map[low]
    return ""


def wiki_text(markdown, link_map=None):
    body = re.sub(r"^#{1,4} [^\n]*\n?", "", markdown.strip(), count=1)

    def repl_wiki_link(match):
        label, target = match.group(1), match.group(2).strip()
        feat_m = re.match(r"^(?:features/)([^/#?]+)$", target)
        candidates = [
            target,
            target.lstrip("/"),
            f"feature:{feat_m.group(1)}" if feat_m else "",
            plain(label).lower(),
        ]
        route = resolve_wiki_route(candidates, link_map)
        return f"[{label}]({route})" if route else label

    body = re.sub(r"\[([^\]]+)\]\(wiki:([^)]*)\)", repl_wiki_link, body)
    return re.sub(r"^\[diagram:[^\]]*\]\s*$", "", body, flags=re.M).strip()


def block_markdown(sec, link_map=None):
    sentences = [x for x in sec.get("sentences") or [] if (x.get("text") or "").strip()]
    texts = [link_words(x, link_map=link_map) for x in sentences]
    block = sec.get("block") or ("prose" if sec.get("layout") == "prose" else "list")
    drawn = "\n\n".join(
        f"```mermaid\n{d['source'].strip()}\n```"
        for d in sec.get("diagrams") or []
        if d.get("kind") == "mermaid" and (d.get("source") or "").strip()
    )
    body = block_body(block, sec, sentences, texts)
    return "\n\n".join(x for x in (drawn, body) if x)


def link_words(sentence, link_map=None):
    links_by_token = {link.get("token"): link for link in sentence.get("links") or [] if link.get("token")}

    def repl(match):
        link = links_by_token.get(match.group(1))
        if not link:
            return ""
        title = link.get("title", "")
        route = resolve_wiki_route(
            [
                link.get("pageId"),
                link.get("nodeKey"),
                link.get("pageKey"),
                f"feature:{link['featureId']}" if link.get("featureId") else "",
                plain(title).lower(),
            ],
            link_map,
        )
        return f"[{title}]({route})" if (route and title) else title

    return re.sub(r"\[\[(\w+)\]\]", repl, sentence["text"]).strip()


def block_body(block, sec, sentences, texts):
    if block in ("prose", "flow", "code"):
        paragraphs = []
        for x, t in zip(sentences, texts):
            if not paragraphs or x.get("newParagraph"):
                paragraphs.append([])
            paragraphs[-1].append(t)
        return "\n\n".join(" ".join(p) for p in paragraphs)
    if block == "steps":
        return "\n".join(f"{i}. {t}" for i, t in enumerate(texts, 1))
    if block == "callout":
        return "\n>\n".join(f"> {t}" for t in texts)
    if block in ("table", "definitions"):
        rows = [[c.strip().replace("|", "/") for c in t.split(CELL)] for t in texts]
        if block == "definitions" or not sec.get("columns"):
            return "\n".join(f"- **{r[0]}** - {' '.join(r[1:])}" for r in rows)
        head = sec["columns"]
        return "\n".join(
            [f"| {' | '.join(head)} |", "|" + "---|" * len(head)]
            + [f"| {' | '.join((r + [''] * len(head))[:len(head)])} |" for r in rows]
        )
    return "\n".join(f"- {t}" for t in texts)


def wiki_sections(page, link_map=None):
    sections = []
    for s in page.get("sections", []):
        if s.get("key") in WIKI_NAV_SECTIONS or s.get("technical"):
            continue
        md_val = s.get("markdown")
        text = wiki_text(md_val.get("text", "") if isinstance(md_val, dict) else md_val or "", link_map=link_map) if md_val else block_markdown(s, link_map=link_map)
        # Preserve authored diagrams alongside Markdown when available.
        if md_val:
            for diagram in s.get("diagrams") or []:
                source = (diagram.get("source") or "").strip()
                if diagram.get("kind") == "mermaid" and source and source not in text:
                    fence = chr(96) * 3
                    text += f"\n\n{fence}mermaid\n{source}\n{fence}"
        level = s.get("level") or (3 if isinstance(md_val, dict) and md_val.get("text", "").lstrip().startswith("### ") else 2)
        if not s.get("title") and sections:
            sections[-1]["text"] = "\n\n".join(x for x in (sections[-1]["text"], text) if x.strip())
            continue
        sections.append({"key": s.get("key", ""), "title": s.get("title", ""), "level": level, "text": text})
    return [s for s in sections if s["text"].strip()]


def load_wiki_raw(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    page = raw.get("data", raw)
    if "sections" not in page and isinstance(page.get("overview"), dict):
        page = page["overview"]
    return page


def parse_wiki_page_obj(page, link_map=None):
    freshness = page.get("freshness", "") or ""
    fresh = re.search(r"commit (\w+) on ([\d-]+)", freshness)
    across = re.search(r"across \d+ repositories \(([^)]*)\) on ([\d-]+)", freshness)
    commit = (fresh.group(1) if fresh else across.group(1) if across else "") or str(page.get("generatedAtCommit") or "")[:7]
    when = (fresh or across).group(2) if (fresh or across) else str(page.get("generatedAt") or "")[:10]
    return {
        "pageId": page.get("pageId") or page.get("page_id") or "",
        "pageKey": page.get("pageKey") or "",
        "featureId": page.get("featureId") or "",
        "title": page.get("title") or page.get("pageTitle", ""),
        "url": page.get("url", ""),
        "commit": commit,
        "generatedAt": when,
        "repoAliases": page.get("repoAliases") or [],
        "partial": bool(page.get("partialIndex")) or "may be incomplete" in freshness,
        "sections": wiki_sections(page, link_map=link_map),
    }


def read_wiki_page(path, link_map=None):
    return parse_wiki_page_obj(load_wiki_raw(path), link_map=link_map)


def read_glossary_pairs(text):
    pairs = [(m.group(1), m.group(2)) for m in re.finditer(r"^\s*[-*]\s+\*\*(.+?)\*\*\s*[-–—:]\s*(.+)$", text, flags=re.M)]
    pairs += [
        (m.group(1), m.group(2))
        for m in re.finditer(r"^\|\s*([^|]+?)\s*\|\s*(.+?)\s*\|$", text, flags=re.M)
        if not re.fullmatch(r"[\s:-]+", m.group(1)) and plain(m.group(1)).lower() not in ("term", "terms")
    ]
    seen = set()
    out = []
    for t, d in pairs:
        t_clean, d_clean = plain(t), plain(d)
        if t_clean and t_clean.lower() not in seen:
            seen.add(t_clean.lower())
            out.append({"term": t_clean, "definition": d_clean})
    return out


def read_glossary(page):
    text = "\n".join(s["text"] for s in page["sections"])
    return read_glossary_pairs(text)


def read_wiki_root(path):
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    root = raw.get("data", raw)
    repos = [
        f"{r['alias']}@{str(r.get('lastResolvedCommitSha') or '')[:7]}".rstrip("@")
        for r in root.get("repositories") or []
        if r.get("alias")
    ]
    cov = root.get("coverage") or {}
    # Support both web-app wiki root JSON and `get_wiki_tree` MCP JSON.
    signals = cov.get("signals") or cov.get("signalCoverage") or {}
    explained = signals.get("explained", signals.get("covered"))
    signal_total = signals.get("total", signals.get("assigned"))
    # The connector caps a long tree: {"items": [...], "truncated": true, "totalCount": 52}.
    nodes = root.get("nodes") or root.get("tree") or []
    total_nodes = len(nodes)
    if isinstance(nodes, dict):
        total_nodes = nodes.get("totalCount") or 0
        nodes = nodes.get("items") or []
    entry = cov.get("entryPoints") or {}
    entry_cited = entry.get("cited") if entry else cov.get("coveredFiles")
    entry_total = entry.get("total") if entry else cov.get("totalFiles")
    coverage = (
        {
            "explained": explained,
            "total": signal_total,
            "entryCited": entry_cited,
            "entryTotal": entry_total,
        }
        if signal_total
        else None
    )
    return {
        "commit": ", ".join(repos),
        "coverage": coverage,
        "url": root.get("url", ""),
        "overviewPageId": root.get("overviewPageId") or "",
        "glossaryPageId": root.get("glossaryPageId") or "",
        "nodes": nodes,
        "totalNodes": max(total_nodes, len(nodes)),
    }


def prose_paragraphs(md_block):
    lines = [l.rstrip() for l in str(md_block or "").splitlines()]
    paras, cur = [], []
    for l in lines:
        s = l.strip()
        if not s:
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        if re.match(r"^(#{1,4}\s|\||```|>|[-*+]\s|\d+\.\s)", s):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(s)
    if cur:
        paras.append(" ".join(cur))
    return [plain(p) for p in paras if plain(p)]


def bullets_in(md_block):
    items = []
    for l in str(md_block or "").splitlines():
        m = re.match(r"^\s*[-*+]\s+(.+)$", l)
        if m:
            items.append(plain(m.group(1)))
    return items


def read_business_from_report01(text01, text09=""):
    """Extract a complete Business Wiki payload automatically from Report 01 (and product ideas from Report 09)."""
    if not text01.strip():
        return None

    # 1. System purpose
    sec1 = section_opt(text01, "System purpose") or section_opt(text01, "Purpose") or section_opt(text01, "Overview")
    purpose_paras = prose_paragraphs(sec1)
    purpose = " ".join(purpose_paras[:2]) if purpose_paras else ""

    # Actors & Scope boundary
    actors = []
    actor_tbl = find_table_opt(text01, "Role", "Description") or find_table_opt(text01, "Actor") or find_table_opt(text01, "User")
    if actor_tbl:
        for r in actor_tbl["rows"]:
            role = plain(col_any(r, "Role", "Actor", "User"))
            desc = plain(col_any(r, "Description", "Responsibility", "What"))
            if role:
                actors.append({"role": role, "desc": desc})

    owns, external = [], []
    scope_tbl = find_table_opt(text01, "Owns") or find_table_opt(text01, "In scope", "External")
    if scope_tbl:
        for r in scope_tbl["rows"]:
            o = plain(col_any(r, "Owns", "In scope"))
            e = plain(col_any(r, "External", "Out of scope"))
            if o:
                owns.append(o)
            if e:
                external.append(e)

    sec7 = section_opt(text01, "External systems") or section_opt(text01, "Integrations")
    ext_tbl = find_table_opt(sec7 or text01, "System") or find_table_opt(sec7 or text01, "Integration")
    integrations = []
    if ext_tbl:
        for r in ext_tbl["rows"]:
            sys_name = plain(col_any(r, "System", "Integration", "Name"))
            role = plain(col_any(r, "Role", "Purpose", "Used by", "Description"))
            if sys_name:
                integrations.append({"name": sys_name, "role": role})
                if sys_name not in " ".join(external):
                    external.append(f"{sys_name}: {role}" if role else sys_name)

    # 2. Capabilities (from §2 map + enriched with §3, §4, §6, §9)
    sec2 = section_opt(text01, "Business capability map") or section_opt(text01, "Capabilities") or text01
    cap_tbl = (
        find_table_opt(sec2, "Capability")
        or find_table_opt(sec2, "Business area")
        or find_table_opt(sec2, "Domain")
        or find_table_opt(sec2, "Feature")
    )
    capabilities = []
    if cap_tbl:
        for r in cap_tbl["rows"]:
            name = plain(col_any(r, "Capability", "Business area", "Domain", "Feature"))
            if not name:
                continue
            app = plain(col_any(r, "App", "Repository", "Service"))
            who = plain(col_any(r, "Who", "User", "Actor"))
            upstream = plain(col_any(r, "Upstream", "Input", "Receives"))
            downstream = plain(col_any(r, "Downstream", "Feeds", "Output"))
            desc = plain(col_any(r, "What", "Purpose", "Description", "Summary"))
            ent_raw = plain(col_any(r, "Data", "Entities", "Records"))
            entities = [e.strip() for e in re.split(r"[,;]", ent_raw) if e.strip()] if ent_raw else []
            for person in (w.strip() for w in who.split(",")):
                if person and not any(a["role"].lower() == person.lower() for a in actors):
                    actors.append({"role": person, "desc": f"Uses {name}."})
            capabilities.append({
                "name": name,
                "app": app,
                "who": who,
                "upstream": upstream,
                "downstream": downstream,
                "summary": desc,
                "rules": [],
                "entities": entities,
                "preserve": "",
                "safetyNet": "",
            })

    # Enrich capabilities from §3 subsections and §4 rules
    sec3 = section_opt(text01, "Per capability") or section_opt(text01, "Capability details")
    for sub_title, sub_body in subsections(sec3):
        cap_obj = next((c for c in capabilities if c["name"].lower() in sub_title.lower() or sub_title.lower() in c["name"].lower()), None)
        if cap_obj:
            if not cap_obj["summary"]:
                ps = prose_paragraphs(sub_body)
                cap_obj["summary"] = ps[0] if ps else ""
            cap_obj["rules"].extend(bullets_in(sub_body)[:4])

    sec4 = section_opt(text01, "Business rules")
    rules_tbl = find_table_opt(sec4, "Rule") if sec4 else None
    all_rules_count = 0
    if rules_tbl:
        all_rules_count = len(rules_tbl["rows"])
        for r in rules_tbl["rows"]:
            rcap = plain(col_any(r, "Capability", "Area", "Domain"))
            rtxt = plain(col_any(r, "Rule", "Description"))
            target = next((c for c in capabilities if rcap and rcap.lower() in c["name"].lower()), None)
            if target and rtxt and len(target["rules"]) < 5:
                target["rules"].append(rtxt)
    elif sec4:
        b_rules = bullets_in(sec4)
        all_rules_count = len(b_rules)
        for sub_title, sub_body in subsections(sec4):
            sb_bullets = bullets_in(sub_body)
            all_rules_count += len(sb_bullets)
            target = next((c for c in capabilities if c["name"].lower() in sub_title.lower()), None)
            if target:
                target["rules"].extend(sb_bullets[:4])

    # 3. Flows (§5 Key end-to-end flows)
    sec5 = section_opt(text01, "Key end-to-end flows") or section_opt(text01, "End-to-end flows") or section_opt(text01, "Core flows")
    flows = []
    for sub_title, sub_body in subsections(sec5):
        dia_m = re.search(r"```mermaid\s*([\s\S]*?)```", sub_body)
        mermaid_src = dia_m.group(1).strip() if dia_m else ""
        text_no_code = re.sub(r"```[\s\S]*?```", "", sub_body)
        ps = prose_paragraphs(text_no_code)
        steps = []
        for l in text_no_code.splitlines():
            m = re.match(r"^\s*(?:\d+\.|[-*])\s+(.+)$", l)
            if m:
                raw_step = plain(m.group(1))
                parts = re.split(r"\s*[—:]\s*", raw_step, maxsplit=1)
                steps.append({"label": parts[0][:70], "detail": parts[1] if len(parts) > 1 else raw_step})
        flows.append({
            "name": re.sub(r"^\d+(\.\d+)*\s*", "", sub_title),
            "summary": ps[0] if ps else "",
            "steps": steps,
            "mermaid": mermaid_src,
        })

    # 4. Preservation list (§9)
    sec9 = section_opt(text01, "Preservation")
    pres_tbl = find_table_opt(sec9 or text01, "Capability", "Why") or find_table_opt(sec9 or text01, "Capability")
    preservation = []
    if pres_tbl:
        for r in pres_tbl["rows"]:
            pcap = plain(col(r, "Capability"))
            if not pcap:
                continue
            why = plain(col_any(r, "Why", "Impact"))
            where = plain(col_any(r, "Where", "Location"))
            snet = plain(col_any(r, "Test", "Safety"))
            preservation.append({"capability": pcap, "why": why, "location": where, "safetyNet": snet})
            match_c = next((c for c in capabilities if pcap.lower() in c["name"].lower() or c["name"].lower() in pcap.lower()), None)
            if match_c:
                match_c["preserve"] = why
                match_c["safetyNet"] = snet

    # 5. "Who Feeds Whom" handoff chain
    handoffs = []
    handoff_tbl = find_table_opt(text01, "Stage", "Receives") or find_table_opt(text01, "From", "To")
    if handoff_tbl:
        for idx, r in enumerate(handoff_tbl["rows"], 1):
            handoffs.append({
                "title": plain(col_any(r, "Stage", "Capability", "Step")) or f"Stage {idx}",
                "module": plain(col_any(r, "Module", "App", "Where")),
                "artifact": plain(col_any(r, "Artifact", "Handoff", "Passes", "Output")),
                "receivesFrom": plain(col_any(r, "Receives", "From", "Input")),
                "rulesApplied": plain(col_any(r, "Rules", "Logic", "What")),
                "handsOffTo": plain(col_any(r, "Hands off", "To", "Feeds", "Next")),
            })
    elif any(c["upstream"] or c["downstream"] for c in capabilities):
        for idx, c in enumerate(capabilities, 1):
            handoffs.append({
                "title": f"{idx}. {c['name']}",
                "module": c["app"],
                "artifact": c["entities"][0] if c["entities"] else "Domain state",
                "receivesFrom": c["upstream"] or (capabilities[idx - 2]["name"] if idx > 1 else "User / External trigger"),
                "rulesApplied": " ".join(c["rules"][:2]) or c["summary"],
                "handsOffTo": c["downstream"] or (capabilities[idx]["name"] if idx < len(capabilities) else "Downstream reporting / storage"),
            })
    elif flows and flows[0]["steps"]:
        for idx, st in enumerate(flows[0]["steps"][:6], 1):
            handoffs.append({
                "title": f"{idx}. {st['label']}",
                "module": flows[0]["name"],
                "artifact": st["label"],
                "receivesFrom": flows[0]["steps"][idx - 2]["label"] if idx > 1 else "Entry trigger",
                "rulesApplied": st["detail"],
                "handsOffTo": flows[0]["steps"][idx]["label"] if idx < len(flows[0]["steps"]) else "Completed outcome",
            })

    # 6. Glossary (§8)
    sec8 = section_opt(text01, "Terms") or section_opt(text01, "Glossary")
    glossary = read_glossary_pairs(sec8) if sec8 else []

    # 7. Business / Product suggestions (Report 09 or Report 01)
    suggestions = []
    prod_tbl = (
        find_table_opt(text09, "Suggestion", "Value")
        or find_table_opt(text09, "Initiative", "Value")
        or find_table_opt(text09, "Opportunity", "Value")
        or find_table_opt(text01, "Opportunity", "Value")
    )
    if prod_tbl:
        for idx, r in enumerate(prod_tbl["rows"], 1):
            suggestions.append({
                "id": plain(col(r, "ID")) or f"P2-{idx}",
                "title": plain(col_any(r, "Suggestion", "Initiative", "Opportunity", "Title")),
                "value": plain(col_any(r, "Value", "Impact", "Why")),
            })

    for idx, cap in enumerate(capabilities, 1):
        cap["slug"] = f"area-{idx}"
        cap["route"] = f"#business/area/{idx}"

    if not owns and capabilities:
        owns = [f"{c['name']}: {c['summary']}" if c["summary"] else c["name"] for c in capabilities[:4]]

    if not (purpose or capabilities or flows or preservation or glossary):
        return None

    return {
        "mode": "report01",
        "sourceLabel": "Report 01 · Business Logic Reference",
        "purpose": purpose,
        "actors": actors,
        "scopeBoundary": {"owns": owns, "external": external},
        "handoffs": handoffs,
        "capabilities": capabilities,
        "rulesCount": all_rules_count or sum(len(c["rules"]) for c in capabilities),
        "flows": flows,
        "preservation": preservation,
        "integrations": integrations,
        "suggestions": suggestions,
        "glossary": glossary,
    }


def _find_tree_page_file(base, page_id="", node_key=""):
    pages_dir = base / "pages"
    if not pages_dir.is_dir():
        return None
    candidates = []
    if page_id and "/" not in page_id and "\\" not in page_id:
        candidates.append(pages_dir / f"{page_id}.json")
    if node_key:
        safe_key = re.sub(r"[^a-zA-Z0-9._-]+", "_", node_key)
        candidates.append(pages_dir / f"{safe_key}.json")
        candidates.append(pages_dir / f"{node_key.replace(':', '-')}.json")
    for p in candidates:
        if p.is_file():
            return p
    return None


def _build_tree_entries(base, root_nodes, skip_ids=()):
    """Build ordered [{node, path, parts: [{node, path}]}] from get_wiki_tree / wiki-root nodes.

    skip_ids are the overview and glossary pages, which have their own place in the viewer. A saved page the
    capped tree left out joins the area of its feature.
    """
    biz_nodes = [
        n for n in root_nodes
        if (not n.get("track") or n.get("track") == "BUSINESS")
        and str(n.get("nodeKey") or "").split(":")[-1] not in ("overview", "glossary")
        and (not n.get("pageId") or n["pageId"] not in skip_ids)
    ]
    if not biz_nodes:
        return []
    by_parent = {}
    for n in biz_nodes:
        by_parent.setdefault(n.get("parentNodeKey") or "__ROOT__", []).append(n)
    for lst in by_parent.values():
        lst.sort(key=lambda x: (int(x.get("ordinal") or 0), str(x.get("number") or "")))

    all_keys = {n.get("nodeKey") for n in biz_nodes}
    top_roots = [n for n in biz_nodes if not n.get("parentNodeKey") or n.get("parentNodeKey") not in all_keys]
    top_roots.sort(key=lambda x: (int(x.get("ordinal") or 0), str(x.get("number") or "")))

    area_nodes = []
    for r in top_roots:
        kids = by_parent.get(r.get("nodeKey"), [])
        # Container wrapper frame (e.g. "Business Domains" with no page of its own): promote its children.
        has_own_page = bool(r.get("pageId") or _find_tree_page_file(base, r.get("pageId") or "", r.get("nodeKey") or ""))
        if not has_own_page and kids:
            area_nodes.extend(kids)
        else:
            area_nodes.append(r)

    def collect_descendants(parent_key):
        out = []
        for ch in by_parent.get(parent_key, []):
            out.append(ch)
            out.extend(collect_descendants(ch.get("nodeKey")))
        return out

    entries = []
    for anode in area_nodes:
        apath = _find_tree_page_file(base, anode.get("pageId") or "", anode.get("nodeKey") or "")
        part_entries = []
        for pnode in collect_descendants(anode.get("nodeKey")):
            ppath = _find_tree_page_file(base, pnode.get("pageId") or "", pnode.get("nodeKey") or "")
            part_entries.append({"node": pnode, "path": ppath})
        entries.append({"node": anode, "path": apath, "parts": part_entries})

    known = {n.get("pageId") for n in root_nodes} | {n.get("nodeKey") for n in root_nodes} | set(skip_ids)
    for path in sorted((base / "pages").glob("*.json")):
        page = load_wiki_raw(path)
        page_id, feature = page.get("pageId") or page.get("page_id"), page.get("featureId")
        if not feature or page_id in known or page.get("pageKey") in known:
            continue
        for entry in entries:
            if (entry["node"] or {}).get("featureId") == feature:
                entry["parts"].append({"node": None, "path": path})
                break
        else:
            warn(f"wiki page {path.name} belongs to no business area in wiki-root.json")
    return entries


def read_business_overview(folder, text01="", text09=""):
    """Load Wiki Business view when present and enrich with Report 01, else auto-build from Report 01."""
    r01_biz = read_business_from_report01(text01, text09)
    base = folder / "evidence" / "wiki-business"
    root = read_wiki_root(base / "wiki-root.json")
    source = json.loads((base / "source.json").read_text(encoding="utf-8")) if (base / "source.json").is_file() else {}
    if root:
        source = {**source, **{k: v for k, v in root.items() if v and k not in ("nodes", "totalNodes")}}

    overview_path = base / "overview.json"
    if not overview_path.is_file() and root.get("overviewPageId"):
        overview_path = _find_tree_page_file(base, root["overviewPageId"], "overview") or overview_path
    if not overview_path.is_file() and not root.get("nodes"):
        return r01_biz

    # Discover area + sub-page layout (either classic area-NN-*.json or get_wiki_tree hierarchy).
    tree_entries = []
    area_files = sorted(
        base.glob("area-*.json"),
        key=lambda p: tuple(int(n) for n in re.match(r"area-(\d+)(?:-(\d+)\b)?", p.stem).groups(default="0"))
        if re.match(r"area-(\d+)(?:-(\d+)\b)?", p.stem) else (999, 0),
    )
    if area_files:
        for path in area_files:
            m = re.match(r"area-(\d+)-(\d+)\b", path.stem)
            if m and tree_entries:
                tree_entries[-1]["parts"].append({"node": None, "path": path})
            elif not m:
                tree_entries.append({"node": None, "path": path, "parts": []})
    elif root.get("nodes"):
        tree_entries = _build_tree_entries(base, root["nodes"], (root.get("overviewPageId"), root.get("glossaryPageId")))
        shown = sum(1 + len(entry["parts"]) for entry in tree_entries)
        listed = root["totalNodes"] - sum(1 for n in root["nodes"] if n.get("pageId") in (root.get("overviewPageId"), root.get("glossaryPageId")))
        source["missingPages"] = max(0, listed - shown)

    # Pass 1: Build complete internal route map for cross-page link rewriting (`[[token]]` & `wiki:...`).
    link_map = {"overview": "#business", "glossary": "#business/glossary"}
    if root.get("overviewPageId"):
        link_map[root["overviewPageId"]] = "#business"
    if root.get("glossaryPageId"):
        link_map[root["glossaryPageId"]] = "#business/glossary"

    def register_target(meta_raw, node, route):
        link_map[route] = route
        for cand in (
            (meta_raw or {}).get("pageId"),
            (meta_raw or {}).get("page_id"),
            (meta_raw or {}).get("pageKey"),
            f"feature:{meta_raw['featureId']}" if (meta_raw or {}).get("featureId") else "",
            (meta_raw or {}).get("title"),
            (meta_raw or {}).get("pageTitle"),
            (node or {}).get("pageId"),
            (node or {}).get("nodeKey"),
            f"feature:{node['featureId']}" if (node or {}).get("featureId") else "",
            (node or {}).get("title"),
        ):
            if cand:
                c = str(cand).strip()
                link_map[c] = route
                link_map[c.lower()] = route

    for a_idx, a_ent in enumerate(tree_entries, 1):
        a_raw = load_wiki_raw(a_ent["path"]) if a_ent["path"] and a_ent["path"].is_file() else {}
        a_route = f"#business/area/{a_idx}"
        register_target(a_raw, a_ent.get("node"), a_route)
        a_ent["raw"] = a_raw
        for p_idx, p_ent in enumerate(a_ent["parts"], 1):
            p_raw = load_wiki_raw(p_ent["path"]) if p_ent["path"] and p_ent["path"].is_file() else {}
            p_route = f"#business/area/{a_idx}/{p_idx}"
            register_target(p_raw, p_ent.get("node"), p_route)
            p_ent["raw"] = p_raw

    # Pass 2: Materialize pages with resolved internal `#business/...` cross-links.
    overview = (
        read_wiki_page(overview_path, link_map=link_map)
        if overview_path.is_file()
        else {"title": "Business Overview", "url": root.get("url", ""), "commit": root.get("commit", ""), "generatedAt": "", "partial": False, "sections": []}
    )
    glossary_path = base / "glossary.json"
    if not glossary_path.is_file() and root.get("glossaryPageId"):
        glossary_path = _find_tree_page_file(base, root["glossaryPageId"], "glossary") or glossary_path
    glossary = read_glossary(read_wiki_page(glossary_path, link_map=link_map)) if glossary_path.is_file() else []

    def build_node_page(raw_obj, node, slug, route):
        if raw_obj:
            parsed = parse_wiki_page_obj(raw_obj, link_map=link_map)
        else:
            node_title = (node or {}).get("title") or slug
            node_sum = (node or {}).get("summary") or ""
            parsed = {
                "pageId": (node or {}).get("pageId") or "",
                "pageKey": (node or {}).get("nodeKey") or "",
                "featureId": (node or {}).get("featureId") or "",
                "title": node_title,
                "url": (node or {}).get("url") or "",
                "commit": source.get("commit") or overview.get("commit", ""),
                "generatedAt": overview.get("generatedAt", ""),
                "repoAliases": (node or {}).get("repoAliases") or [],
                "partial": False,
                "sections": [{"key": "summary", "title": "Overview", "level": 2, "text": node_sum}] if node_sum else [],
            }
        parsed["slug"] = slug
        parsed["route"] = route
        parsed["nodeKey"] = (node or {}).get("nodeKey") or parsed.get("pageKey", "")
        parsed["summary"] = (node or {}).get("summary") or ""
        if not parsed.get("repoAliases") and (node or {}).get("repoAliases"):
            parsed["repoAliases"] = node["repoAliases"]
        return parsed

    areas = []
    for a_idx, a_ent in enumerate(tree_entries, 1):
        area_obj = build_node_page(a_ent.get("raw"), a_ent.get("node"), f"area-{a_idx}", f"#business/area/{a_idx}")
        parts = []
        for p_idx, p_ent in enumerate(a_ent["parts"], 1):
            parts.append(build_node_page(p_ent.get("raw"), p_ent.get("node"), f"area-{a_idx}-{p_idx}", f"#business/area/{a_idx}/{p_idx}"))
        area_obj["parts"] = parts
        areas.append(area_obj)

    if not areas:
        warn("evidence/wiki-business has no area-*.json or tree business areas — the Business overview shows no business areas")

    wiki_payload = {
        "mode": "wiki",
        "sourceLabel": "Origin Business Wiki",
        "source": {
            "environment": source.get("environment", ""),
            "url": source.get("url") or overview.get("url", ""),
            "coverage": source.get("coverage"),
            "commit": source.get("commit") or overview.get("commit", ""),
            "generatedAt": overview.get("generatedAt", ""),
            "missingPages": source.get("missingPages", 0),
            "partial": any(p.get("partial") for p in [overview, *areas, *(q for a in areas for q in a.get("parts", []))]),
        },
        "overview": overview,
        "areas": areas,
        "glossary": glossary or (r01_biz["glossary"] if r01_biz else []),
    }
    if r01_biz:
        for k in ("purpose", "actors", "scopeBoundary", "handoffs", "capabilities", "rulesCount", "flows", "preservation", "integrations", "suggestions"):
            if r01_biz.get(k):
                wiki_payload[k] = r01_biz[k]
    return wiki_payload


# ---------- Recommendations, Burn-Down, Estate Metrics & Auto overviewInsights ----------------------

def read_recommendations(text09, text10, text11, text08, text01, findings, fix_first, barriers, waves):
    """Extract priority-ordered concrete recommendations (P0..P3), with smart fallback for older reports."""
    recs = []
    seen_titles = set()

    def add_rec(rec):
        key = rec["title"].lower()
        if key in seen_titles:
            return
        seen_titles.add(key)
        recs.append(rec)

    # 1. Explicit tables in Report 09 (if present)
    track_tables = [
        ("immediate", "P0", "Immediate", 11),
        ("quickwins", "P1", "Quick win", 9),
        ("quickwins", "P1", "Operational", 8),
        ("product", "P2", "Product", 9),
        ("product", "P2", "Business", 9),
    ]
    for track, prio, keyword, src_rep in track_tables:
        tbl = (
            find_table_opt(text09, "Title", "Why", where=keyword)
            or find_table_opt(text09, "Suggestion", "Value", where=keyword)
            or find_table_opt(text09, "Recommendation", "Why", where=keyword)
            or find_table_opt(text09, "Action", "Outcome", where=keyword)
        )
        if not tbl:
            continue
        for idx, row in enumerate(tbl["rows"], 1):
            title = plain(col_any(row, "Title", "Suggestion", "Recommendation", "Action", "Initiative"))
            if not title:
                continue
            rid = plain(col(row, "ID")) or f"{prio}-{idx}"
            eff_raw = plain(col_any(row, "Complexity", "Tier", "Timeline", "Effort"))
            sizing = parse_sizing(eff_raw)
            steps_raw = plain(col_any(row, "Steps", "How", "Remediation"))
            steps = [s.strip() for s in re.split(r";|\n", steps_raw) if s.strip()] if steps_raw else []
            closes = re.findall(r"\b(?:R|L|BL|B|S)-\d+\b", plain(col_any(row, "Resolves", "Closes", "Links", "Risks")))
            add_rec({
                "id": rid,
                "priority": prio,
                "track": track,
                "owner": plain(col_any(row, "Owner", "Team", "Track")) or ("Product" if prio == "P2" else "Engineering"),
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "title": title,
                "outcome": plain(col_any(row, "Outcome", "Expected outcome", "Value")),
                "why": plain(col_any(row, "Why", "Impact")),
                "steps": steps or [plain(col_any(row, "Action", "How", "Outcome")) or title],
                "closes": closes,
                "sourceReport": src_rep,
            })

    # 2. P0 Immediate Patching fallback from Fix-First (Report 10) + Confirmed Critical/High (Report 11)
    if not any(r["track"] == "immediate" for r in recs):
        idx = 0
        for f in fix_first:
            idx += 1
            linked_obj = next((x for x in findings if x["id"] == f["id"]), {})
            sizing = parse_sizing(f.get("effort") or linked_obj.get("roughTime", ""))
            rem = linked_obj.get("remediation") or f.get("why") or "Apply remediation and verify with regression test."
            add_rec({
                "id": f"P0-{idx}",
                "priority": "P0",
                "track": "immediate",
                "owner": linked_obj.get("domain", "Security") if linked_obj.get("domain") in ("Security", "Business Logic") else "Engineering",
                "tier": sizing["tier"],
                "roughTime": sizing["roughTime"],
                "title": f["title"],
                "outcome": f"Resolves {f['id']} ({linked_obj.get('severity', f.get('severity', 'high')).upper()}).",
                "why": f.get("why") or "Highest exposure and urgency in the estate.",
                "steps": [s.strip() for s in re.split(r";\s+", rem) if s.strip()][:3],
                "closes": [f["id"]] + linked_obj.get("linkedIds", [])[:2],
                "sourceReport": linked_obj.get("report", 10),
            })
        for f in findings:
            if f["status"] == "Confirmed" and f["severity"] in ("critical", "high") and not any(f["id"] in r["closes"] for r in recs):
                idx += 1
                add_rec({
                    "id": f"P0-{idx}",
                    "priority": "P0",
                    "track": "immediate",
                    "owner": f["domain"],
                    "tier": f["tier"],
                    "roughTime": f["roughTime"],
                    "title": f["title"],
                    "outcome": f"Eliminates confirmed {f['severity']} issue {f['id']}.",
                    "why": f.get("impact") or f"Confirmed runtime risk in {f['app']}.",
                    "steps": [f["remediation"]] if f.get("remediation") else ["Remediate affected handler and add verification test."],
                    "closes": [f["id"]] + f.get("linkedIds", []),
                    "sourceReport": f.get("report", 11),
                })

    # 3. P1 Quick Wins & Operational fallback from Tier S/M non-P0 risks & ops/testing gaps
    if not any(r["track"] == "quickwins" for r in recs):
        used_ids = {cid for r in recs for cid in r["closes"]}
        qw_candidates = [
            f for f in findings
            if f["id"] not in used_ids
            and f["tier"] in ("S", "M")
            and f["domain"] in ("Delivery & Ops", "Technical & Correctness", "Business Logic", "Performance")
            and f["severity"] in ("high", "medium")
        ]
        for idx, f in enumerate(qw_candidates[:4], 1):
            add_rec({
                "id": f"P1-{idx}",
                "priority": "P1",
                "track": "quickwins",
                "owner": "QA / Ops" if f["domain"] == "Delivery & Ops" else "Engineering",
                "tier": f["tier"],
                "roughTime": f["roughTime"],
                "title": f["title"],
                "outcome": f"Improves stability & reduces regression risk in {f['app']}.",
                "why": f"Low-complexity ({f['tier']}) fix addressing {f['category']} before major upgrades.",
                "steps": [f["remediation"]] if f.get("remediation") else ["Verify and resolve in current sprint."],
                "closes": [f["id"]],
                "sourceReport": f.get("report", 10),
            })

    # 4. P3 Structural Modernization from recommended waves / top blocking barriers
    if not any(r["track"] == "modernization" for r in recs):
        blocking = [b for b in barriers if b["impact"] == "blocks"]
        for idx, w in enumerate(waves[1:] if len(waves) > 1 else waves, 1):
            add_rec({
                "id": f"P3-{idx}",
                "priority": "P3",
                "track": "modernization",
                "owner": "Architecture",
                "tier": w.get("tier", "L"),
                "roughTime": w.get("window", "~1–3 months"),
                "title": w["name"],
                "outcome": w.get("gate") or "Advances target-platform migration milestone.",
                "why": w.get("note") or "Executes the recommended modernization wave.",
                "steps": [f"{b['id']}: {b['title']}" for b in barriers if b["id"] in w.get("barriers", [])]
                         or ([w["note"]] if w.get("note") else ["Complete wave deliverables and verify decision gate."]),
                "closes": w.get("barriers") or ([b["id"] for b in blocking[:3]] if idx == 1 else []),
                "sourceReport": 9,
            })

    prio_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    recs.sort(key=lambda r: (prio_rank.get(r["priority"], 9), r["id"]))
    return recs


def burndown_from_barriers(findings, risks, barriers, waves):
    """Share of severity-weighted findings still open after each wave.

    A wave closes the findings its barriers name in report 06, plus any its own row names in report 09.
    Every point comes from those links. With none there is no curve: never invent percentages.
    """
    sev_w = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    points = {f["id"]: sev_w.get(f["severity"], 1) for f in findings}
    total = sum(points.values())
    if not total or not waves:
        return None
    items = {b["id"]: b.get("items", []) for b in barriers}
    bundled = {r["id"]: r.get("leads", []) for r in risks if r["id"] not in points}
    merged = {}  # an ID the unified list folded into another finding
    for f in findings:
        for linked in f.get("linkedIds") or []:
            if linked not in points:
                merged.setdefault(linked, []).append(f["id"])

    def resolve(item):
        if item in points:
            return [item]
        return bundled.get(item) or merged.get(item) or []

    closed, out = set(), [{"label": "Today", "val": 100, "note": f"{len(points)} findings and leads open"}]
    for w in waves:
        named = list(w.get("closes", [])) + [item for bid in w.get("barriers", []) for item in items.get(bid, [])]
        closed.update(k for item in named for k in resolve(item) if k in points)
        left = sum(v for k, v in points.items() if k not in closed)
        out.append({"label": w["label"], "val": round(left / total * 100),
                    "note": f"{len(points) - len(closed)} still open. {w.get('gate', '')}"})
    return out if closed else None


def read_estate_metrics_and_topology(reports, snapshot, apps, biz, findings, scan, options):
    """Extract holistic 360-degree system metrics, topology nodes/links, and posture bars from reports."""
    text = lambda n: reports.get(n, {}).get("text", "")

    # Files total from Report 02
    files_vals = [a["files"] for a in apps if a.get("files") is not None]
    files_total = sum(files_vals) if files_vals else None

    # Entry points from Report 03 / 08
    routes_m = re.findall(r"\b(\d+)\s+(?:HTTP\s+)?routes?\b", text(3) + " " + text(2), re.I)
    routes_count = max((int(x) for x in routes_m), default=None)

    # Data estate from Report 07 §1
    t7_tbl = find_table_opt(text(7), "Storage") or find_table_opt(text(7), "Engine") or find_table_opt(text(7), "Entity")
    entities_count = 0
    datastores = []
    if t7_tbl:
        for r in t7_tbl["rows"]:
            eng = plain(col_any(r, "Engine", "Storage", "Database"))
            app_n = plain(col(r, "App"))
            ec = plain(col_any(r, "Entit", "Tables"))
            m_e = re.search(r"(\d+)", ec)
            if m_e:
                entities_count += int(m_e.group(1))
            if eng and eng.lower() not in ("total", "sum"):
                datastores.append({"name": eng, "app": app_n, "entities": int(m_e.group(1)) if m_e else None})

    # Integrations from Report 01 / 08
    integrations = (biz or {}).get("integrations", []) if isinstance(biz, dict) else []
    if not integrations and text(8):
        t8_ext = find_table_opt(section_opt(text(8), "External") or text(8), "System")
        if t8_ext:
            integrations = [{"name": plain(col(r, "System")), "role": plain(col_any(r, "Role", "Purpose"))} for r in t8_ext["rows"] if plain(col(r, "System"))]

    # Posture pillars (evidence-backed only)
    ready_reports = sum(1 for n in range(1, 12) if n in reports)
    confirmed_urgent = sum(1 for f in findings if f["status"] == "Confirmed" and f["severity"] in ("critical", "high"))
    leads_total = sum(1 for f in findings if f["status"] == "Lead")
    cov = ((biz or {}).get("source") or {}).get("coverage") or {}
    stated = re.search(r"explains \**(\d+) of (\d+)\** code signals", text(1))
    if not cov.get("total") and stated:
        cov = {"explained": int(stated.group(1)), "total": int(stated.group(2))}
    cov_pct = round(cov["explained"] / cov["total"] * 100) if cov.get("total") else (100 if biz else 0)
    cov_note = f" · wiki explains {cov['explained']} of {cov['total']} code signals" if cov.get("total") else ""
    scan_total = sum(scan.get(k) or 0 for k in ("confirmed", "needsInspection", "unverified", "rejected"))
    scan_settled = (scan.get("confirmed") or 0) + (scan.get("rejected") or 0)

    posture = [
        {"label": "Business Domain Clarity", "score": cov_pct, "tone": "var(--ok)",
         "note": f"{len((biz or {}).get('capabilities', []) or (biz or {}).get('areas', []))} domains mapped{cov_note}" if biz else "Awaiting Report 01"},
        {"label": "Assessment Coverage", "score": round(ready_reports / 11 * 100), "tone": "var(--accent)",
         "note": f"{ready_reports}/11 reports complete"},
        {"label": "Scan Issues With a Verdict", "score": round(scan_settled / scan_total * 100) if scan_total else 0,
         "tone": "var(--high)",
         "note": f"{scan_settled} of {scan_total} confirmed or rejected · none of the {scan.get('unverified')} unverified is Critical or High"
                 if re.search(r"None of the \**\d+\** unverified issues is Critical or High", text(10))
                 else f"{scan_settled} of {scan_total} confirmed or rejected"},
    ]
    chosen = next((o for o in options if o.get("recommended")), None)
    if chosen and chosen.get("composite"):
        posture.append({
            "label": "Recommended Path Fit",
            "score": min(100, round((chosen["composite"] / 5.0) * 100)),
            "tone": "var(--chart-2)",
            "note": f"Composite {chosen['composite']}/5.0",
        })

    # Topology structure for Overview SVG
    topo_apps = []
    for a in apps:
        # With one repository, every finding belongs to it, whatever folder the report names.
        f_count = len(findings) if len(apps) == 1 else sum(1 for f in findings if f["app"].lower() == a["name"].lower())
        topo_apps.append({
            "id": re.sub(r"[^a-z0-9]+", "-", a["name"].lower()).strip("-"),
            "name": a["name"],
            "stack": a["stack"],
            "role": a["role"],
            "files": a.get("files"),
            "findings": f_count,
        })

    return {
        "estateMetrics": {
            "appsCount": len(apps),
            "filesTotal": files_total,
            "capabilitiesCount": len((biz or {}).get("capabilities", []) or (biz or {}).get("areas", [])),
            "rulesCount": (biz or {}).get("rulesCount"),
            "flowsCount": len((biz or {}).get("flows", [])),
            "routesCount": routes_count,
            "entitiesCount": entities_count or None,
            "datastoresCount": len(datastores) or None,
            "integrationsCount": len(integrations) or None,
            "integrationNames": ", ".join(i["name"] for i in integrations[:4]),
            "findingsCount": len(findings),
            "confirmedUrgent": confirmed_urgent,
            "leadsCount": leads_total,
        },
        "posture": posture,
        "topology": {
            "actors": [a["role"] for a in ((biz or {}).get("actors", []))[:3]],
            "applications": topo_apps,
            "datastores": datastores[:4],
            "integrations": integrations[:6],
        },
    }


def inventory_composition_rows(inventory_text, apps):
    """Use non-overlapping areas for one repository, grouping small areas into Other."""
    if len(apps) != 1:
        return [{"label": a["name"], "value": a["files"]} for a in apps if isinstance(a.get("files"), int) and a["files"] >= 0]
    table = find_table_opt(inventory_text, "Area", "Indexed files")
    if not table:
        return [{"label": apps[0]["name"], "value": apps[0]["files"]}] if isinstance(apps[0].get("files"), int) else []
    areas = []
    for row in table["rows"]:
        path = plain(col(row, "Area"))
        match = re.search(r"\d[\d,]*", plain(col(row, "Indexed files")))
        if not path or not match or path.lower().startswith("total"):
            continue
        label = plain(col_any(row, "Visual label", "Display label")) or path.strip("/").replace("-", " ").title()
        areas.append({"label": label, "value": int(match.group().replace(",", ""))})
    total = apps[0].get("files")
    if not isinstance(total, int) or sum(row["value"] for row in areas) > total:
        return [{"label": apps[0]["name"], "value": total}] if isinstance(total, int) else areas[:5]
    areas.sort(key=lambda row: row["value"], reverse=True)
    shown = areas[:4]
    other = total - sum(row["value"] for row in shown)
    if other:
        shown.append({"label": "Other areas", "value": other})
    return shown


def read_overview_insights(reports, biz, apps, barriers, waves):
    """Build evidence-backed overview card models from the Markdown reports."""
    insights = {}
    file_of = lambda n: f"technical/{reports[n]['path'].name}" if n in reports else ""

    # Report 01 -> flow
    if 1 in reports and biz:
        steps = []
        if biz.get("flows") and biz["flows"][0].get("steps"):
            steps = [{"label": s["label"], "detail": s.get("detail", "")} for s in biz["flows"][0]["steps"][:5]]
        elif biz.get("capabilities"):
            steps = [{"label": c["name"], "detail": c.get("summary", "")} for c in biz["capabilities"][:5]]
        if steps:
            insights["1"] = {"type": "flow", "source": file_of(1), "label": biz["flows"][0].get("name", "Business journey") if biz.get("flows") else "Business journey", "steps": steps}

    # Report 02 -> composition (non-overlapping file counts)
    if 2 in reports and apps:
        rows = inventory_composition_rows(reports[2]["text"], apps)
        if rows:
            insights["2"] = {"type": "composition", "source": file_of(2), "label": "Indexed files by area" if len(apps) == 1 else "Source files across repositories", "rows": rows}

    # Report 03 -> facts (hotspots or structural findings)
    if 3 in reports:
        t3 = find_table_opt(reports[3]["text"], "Symbol") or find_table_opt(reports[3]["text"], "Hotspot")
        if t3 and t3["rows"]:
            rows = [
                {"label": plain(col_any(r, "Symbol", "Hotspot", "Service")),
                 "value": plain(col_any(r, "Callers", "Total", "Count")),
                 "detail": plain(col_any(r, "App", "Role", "File")),
                 "shortLabel": plain(col(r, "Role"))}
                for r in t3["rows"][:5]
            ]
            rows = [r for r in rows if r["label"]]
            if rows:
                insights["3"] = {"type": "facts", "source": file_of(3), "rows": rows}

    # Report 04 -> layers (technology stack / dependencies)
    if 4 in reports:
        t4 = find_table_opt(reports[4]["text"], "Dependency") or find_table_opt(reports[4]["text"], "Package") or find_table_opt(reports[4]["text"], "Technology")
        if t4 and t4["rows"]:
            rows = [
                {"label": plain(col_any(r, "Dependency", "Package", "Technology", "Component")),
                 "value": plain(col_any(r, "Version", "Status", "Role")),
                 "detail": plain(col_any(r, "App", "Role", "Notes"))}
                for r in t4["rows"][:5]
            ]
            rows = [r for r in rows if r["label"]]
            if rows:
                insights["4"] = {"type": "layers", "source": file_of(4), "rows": rows}

    # Report 05 -> matrix (compatibility verdict per app)
    if 5 in reports:
        t5 = find_table_opt(reports[5]["text"], "Application", "Verdict") or find_table_opt(reports[5]["text"], "App", "Verdict")
        if t5 and t5["rows"]:
            rows = [
                {"label": plain(col_any(r, "Application", "App")),
                 "value": plain(col(r, "Verdict")),
                 "confidence": plain(col(r, "Confidence")) or "Confirmed",
                 "detail": plain(col_any(r, "Notes", "Blockers", "Target"))}
                for r in t5["rows"][:5]
            ]
            rows = [r for r in rows if r["label"]]
            if rows:
                insights["5"] = {"type": "matrix", "source": file_of(5), "leftLabel": "Application", "rightLabel": "Verdict", "rows": rows}

    # Report 07 -> facts (storage summary)
    if 7 in reports:
        t7 = find_table_opt(reports[7]["text"], "Storage") or find_table_opt(reports[7]["text"], "Engine") or find_table_opt(reports[7]["text"], "App")
        if t7 and t7["rows"]:
            rows = [
                {"label": plain(col_any(r, "Storage", "App", "Engine")),
                 "value": f"{plain(col_any(r, 'Entit', 'Engine', 'ORM'))} entities" if plain(col(r, "Entit")).isdigit() else plain(col_any(r, "Engine", "Entit", "ORM")),
                 "detail": plain(col_any(r, "Notes", "ORM", "FK"))}
                for r in t7["rows"][:5]
            ]
            rows = [r for r in rows if r["label"]]
            if rows:
                insights["7"] = {"type": "facts", "source": file_of(7), "rows": rows}

    # Report 08 -> layers (deployable services)
    if 8 in reports:
        t8 = find_table_opt(reports[8]["text"], "Service") or find_table_opt(reports[8]["text"], "Job")
        if t8 and t8["rows"]:
            rows = [
                {"label": plain(col_any(r, "Service", "Job", "Name")),
                 "value": plain(col_any(r, "Runtime", "Image", "Stage")),
                 "detail": plain(col_any(r, "Port", "Trigger", "Purpose"))}
                for r in t8["rows"][:5]
            ]
            rows = [r for r in rows if r["label"]]
            if rows:
                insights["8"] = {"type": "layers", "source": file_of(8), "rows": rows}

    return insights


def metrics(risks, findings, scan, barriers, options, rec_name, rec_note):
    high = sum(1 for f in findings if f["severity"] == "high")
    crit = sum(1 for f in findings if f["severity"] == "critical")
    confirmed_urgent = sum(1 for f in findings if f["status"] == "Confirmed" and f["severity"] in ("critical", "high"))
    chosen = next((o for o in options if o.get("recommended")), None)
    top_tier = max((TIERS.index(b["tier"]) for b in barriers if b.get("tier") in TIERS), default=1)
    return [
        {
            "label": "Findings & Risks",
            "value": str(len(findings)),
            "tone": "warning",
            "note": f"{confirmed_urgent} confirmed High or Critical · {high + crit - confirmed_urgent} possible High still to check",
            "link": "#risks",
        },
        {
            "label": "Security scan",
            "value": "Re-run needed",
            "tone": "warning",
            "note": f"the scan of {scan.get('date')} did not complete — nothing was examined",
            "link": "#risks",
        }
        if scan.get("incomplete")
        else {
            "label": "Confirmed urgent",
            "value": str(confirmed_urgent or scan.get("confirmed", 0)),
            "tone": "danger",
            "note": "content awaits the scan export" if scan.get("exportAwaited") else f"scan of {scan.get('date')}",
            "link": "#risks",
        },
        {
            "label": "Modernization barriers",
            "value": f"{len(barriers)} areas",
            "tone": "neutral",
            "note": f"up to Tier {TIERS[top_tier]} scope · capacity-independent",
            "link": "#report-06",
        },
        {
            "label": "Recommended approach · draft",
            "value": rec_name or (chosen["name"] if chosen else "Draft"),
            "tone": "neutral",
            "note": (
                f"{rec_note.rstrip('.')}. Preliminary window {chosen['preliminaryWindow']} (Tier {chosen['tier']})."
                if chosen
                else rec_note
            ),
            "link": "#recommendations",
        },
    ]


def build(folder):
    reports = read_reports(folder)
    text = lambda n: reports.get(n, {}).get("text", "")
    snapshot_path = folder / "evidence" / "origin-snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8")) if snapshot_path.is_file() else {}
    if not snapshot:
        warn("evidence/origin-snapshot.json not found — write it from get_project_overview and find_symbol")

    risks = read_risks(text(10))
    issues = read_issues(text(11), risks)
    findings = build_unified_findings(risks, issues)
    fix_first = read_fix_first(text(10), risks)
    barriers = read_barriers(text(6))
    options = read_options(text(9))
    waves = read_waves(text(9))
    summary, rec_name, rec_note, needs = read_plain_summary(text(9))

    client_raw = header_field(text(10), "Client")
    if client_raw and " — " in client_raw:
        client, _, product = client_raw.partition(" — ")
    elif client_raw:
        client, product = client_raw, snapshot.get("project", {}).get("title", "")
    else:
        m_title = re.search(r"^\*\*(.+?)\*\*$", text(10), flags=re.M)
        if m_title:
            client, _, product = m_title.group(1).partition(" — ")
        else:
            client, product = snapshot.get("project", {}).get("title", "Client"), ""

    purposes = read_purposes()
    apps = read_applications(snapshot, text(2))
    biz = read_business_overview(folder, text(1), text(9))
    recommendations = read_recommendations(text(9), text(10), text(11), text(8), text(1), findings, fix_first, barriers, waves)
    for option in options:
        if option["recommended"]:
            option["why"] = rec_note
    risk_burndown = burndown_from_barriers(findings, risks, barriers, waves) or []
    if not waves:
        warn("report 09: no execution waves found — section 6 needs the wave table from the report 09 guide")
    elif not risk_burndown:
        warn("no risk burn-down: name each wave's barriers in report 09 and each barrier's R-/L-/I-/BL- IDs in "
             "report 06's Evidence column")
    if (biz or {}).get("mode") != "wiki":
        warn("no Business wiki export in evidence/wiki-business — the Business Wiki shows only report 01's summaries")
    estate = read_estate_metrics_and_topology(reports, snapshot, apps, biz, findings, issues["scan"], options)
    overview_insights = read_overview_insights(reports, biz, apps, barriers, waves)

    return {
        "client": client.strip(),
        "title": f"{product.strip()} modernization assessment".strip(),
        "preparedBy": "FlairsTech" if "FlairsTech" in text(10)[:800] else "",
        "date": header_field(text(10), "Date"),
        "status": header_field(text(10), "Status"),
        "summary": summary,
        "origin": {
            **snapshot.get("project", {}),
            "readAt": snapshot.get("readAt", ""),
            "repositories": snapshot.get("repositories", []),
        },
        "applications": apps,
        "estateMetrics": estate["estateMetrics"],
        "posture": estate["posture"],
        "topology": estate["topology"],
        "metrics": metrics(risks, findings, issues["scan"], barriers, options, rec_name, rec_note),
        "fixFirst": fix_first,
        "risks": risks,
        "issues": issues,
        "findings": findings,
        "groupedRisks": grouped_entries(risks, issues),
        "barriers": barriers,
        "recommendations": recommendations,
        "options": options,
        "waves": waves,
        "riskBurndown": risk_burndown,
        "notAssessed": needs,
        "businessOverview": biz,
        "overviewInsights": overview_insights,
        "reports": [
            {
                "number": n,
                "title": purposes.get(n, ("", ""))[0],
                "purpose": purposes.get(n, ("", ""))[1],
                "status": report_status(text(n), n) if n in reports else "not-started",
                "file": f"technical/{reports[n]['path'].name}" if n in reports else "",
            }
            for n in range(1, 12)
        ],
    }


def build_wiki_visual_models(data):
    """Prepare source linked presentation models for the Business Wiki."""
    biz = data.get("businessOverview") or {}
    if not biz:
        return
    if not biz.get("areas"):
        areas = []
        for i, cap in enumerate(biz.get("capabilities") or [], 1):
            sections = []
            if cap.get("summary"):
                sections.append({"key": "overview", "title": "Overview", "level": 2, "text": cap["summary"]})
            if cap.get("rules"):
                sections.append({"key": "rules", "title": "Business rules", "level": 2,
                                 "text": "\n".join("- " + rule for rule in cap["rules"])})
            areas.append({"title": cap["name"], "summary": cap.get("summary", ""),
                          "route": f"#business/area/{i}", "sections": sections, "parts": []})
        biz["areas"] = areas
    models = {}
    def visit(page):
        candidates = []
        for section in page.get("sections") or []:
            title, text = section.get("title", ""), section.get("text", "")
            if not title or not text:
                continue
            steps = re.findall(r"^\s*\d+\.\s+(.+)$", text, re.M)
            cases = re.findall(r"^\s*[-*]\s+((?:if|when|unless|otherwise)\b.+)$", text, re.M | re.I)
            if re.search(r"lifecycle|journey|process|workflow|steps|stages|states|how .* works", title, re.I):
                if 2 <= len(steps) <= 8:
                    values = []
                    for step in steps:
                        detail = plain(step)
                        label = re.split(r"\s+[—–]\s+|:\s+|(?<=\.)\s+", detail, maxsplit=1)[0]
                        values.append([label[:55], label[:90], detail])
                    candidates.append({"title": title, "source": title, "steps": values})
            elif 2 <= len(cases) <= 6:
                values = []
                for case in cases:
                    parts = re.split(r":\s+|\s+[—–]\s+", plain(case), maxsplit=1)
                    values.append([parts[0], parts[1] if len(parts) > 1 else plain(case)])
                candidates.append({"title": title, "source": title, "decision": values})
        if candidates:
            models[page["title"].lower()] = candidates[:3]
        for child in page.get("parts") or []:
            visit(child)
    for page in biz.get("areas") or []:
        visit(page)
    biz["visualModels"] = models


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    folder = Path(sys.argv[1])
    data = build(folder)
    build_wiki_visual_models(data)
    data_path = folder / "viewer-data.json"
    if data_path.is_file():
        try:
            previous = json.loads(data_path.read_text(encoding="utf-8"))
            if isinstance(previous, dict) and isinstance(previous.get("businessOverview"), dict) and data.get("businessOverview"):
                old_biz = previous["businessOverview"]
                for key in ("visualModels", "flowModels"):
                    if isinstance(old_biz.get(key), dict):
                        data["businessOverview"][key] = {**data["businessOverview"].get(key, {}), **old_biz[key]}
            if isinstance(previous, dict) and isinstance(previous.get("overviewInsights"), dict):
                data["overviewInsights"] = {**previous["overviewInsights"], **data["overviewInsights"]}
        except Exception:
            pass
    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    for warning in WARNINGS:
        print(f"warning: {warning}")
    print(
        f"wrote {data_path}: {len(data['findings'])} findings ({len(data['risks'])} risks, "
        f"{len(data['issues']['confirmed'])} confirmed, {len(data['issues']['leads'])} leads), "
        f"{len(data['barriers'])} barriers, {len(data['recommendations'])} recommendations, {len(data['options'])} options"
    )


if __name__ == "__main__":
    main()
