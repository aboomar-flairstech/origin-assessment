"""What build_package.py --client changes, so the file a client receives holds none of our internal rules.

Each entry of EDITS is (exact text, replacement) and must match once: when the playbook changes, building stops
until the edit is checked again. INTERNAL lists words that must not be left in the result. The report
layout, the numbers and the page design are the same in both editions.
"""

EDITS = {
  "SKILL.md": (
    ("An earlier assessment (2026) was written by hand-driven sessions. It was good, but\n"
     "its weak spots are the ones a client notices: one report called a framework \"Laravel 8\" while the\n"
     "others said 9, an option's effort was \"it depends\", and two reports linked to sections that did\n"
     "not exist. This playbook prevents those by (1) taking every fact from a tool result, (2) writing\n"
     "the synthesis reports last from the finished fact reports, and (3) running a consistency pass\n"
     "before anything is shared.",
     "Reports written by hand drift apart: two of them name different versions, an effort reads \"it\n"
     "depends\", a link points nowhere. This playbook prevents that by (1) taking every fact from a tool\n"
     "result, (2) writing the synthesis reports last from the finished fact reports, and (3) running a\n"
     "consistency pass before anything is shared."),
    ("the client's engineers, our delivery team", "the client's engineers"),
    ("default `docs-untracked/<client>-assessment/<YYYY-MM-DD>/`,\n"
     "which git ignores — client findings must never be committed to the product repository):",
     "default `origin-assessment/<YYYY-MM-DD>/`).\n"
     "The findings are confidential: keep the folder out of shared or public repositories:"),
    ("the user must sign in to the `origin` connector (`/mcp` in Claude Code,\n"
     "   or the connectors menu in Claude); nothing else can proceed.",
     "the user must sign in to the `origin` connector in their AI app\n"
     "   (in the AI tool's list of connections); nothing else can proceed."),
    ("If there is none, ask the user to run `/scan` in the\n"
     "   project's Origin thread and wait for it, because reports 10 and 11 need it. If the connector\n"
     "   has no scan tools (older deployment), ask for the scan report's Markdown export instead.",
     "Reports 10 and 11 need it. If there is none, or the\n"
     "   connector has no scan tools, tell the user to ask their FlairsTech contact for a scan report."),
    ("the team, not the model, signs off sizing and the recommendation.",
     "a person, not the model, signs off sizing and the recommendation."),
    ("write \"default not confirmed\" and ask the team;", "write \"default not confirmed\" and ask the user;"),
    ("Do not send or publish\nanything — sharing with the client is the team's decision.",
     "Do not send or publish\nanything — sharing the reports is the user's decision."),
    ("  searches or any outside service. Do not copy content from another client's assessment — reuse\n"
     "  structure only.", "  searches or any outside service."),
    ("| `list_thread_messages` | Context from the project thread (needs a thread id; use only when the user points to one) |\n", ""),
    ("| Risks the team already recorded. Report 10 must reconcile with them: same risk → same severity, or explain "
     "the difference. Read `live` **and** `suggested` (waiting for the team's review); `source: CLIENT` means the "
     "client raised it; `isSharedWithClient: false` means the client cannot see it (see \"Private risks\" in report 10) |",
     "| Risks already recorded. Report 10 must reconcile with them: same risk → same severity, or explain the "
     "difference. Read `live` **and** `suggested` (waiting for review); `source: CLIENT` means the client raised it |"),
    ("Both are team-only (internal project access) and read-only.", "Both are read-only."),
    ("stop and ask the user to run `/scan`.\n- Page",
     "stop and tell the user to ask their FlairsTech contact.\n- Page"),
    ("If the tools are missing from the connector (an older Origin deployment), use the scan report the\n"
     "user exported from Origin (`report.md`) and cite issues by issue key.",
     "If the tools are missing from the connector, use the scan report the user received from FlairsTech\n"
     "(`report.md`) and cite issues by issue key."),
    ("report: for an education product it was the pedagogy; here it is whatever the client's product exists to do.",
     "report: it covers whatever the client's product exists to do."),
    ("A full edge export of every call (an appendix in earlier assessments). The client",
     "A full edge export of every call. The client"),
    ("report \"Estimates — for review by the delivery lead\" in `REVIEW.md`; the team signs these off.",
     "report \"Estimates — for review\" in `REVIEW.md`; a person signs these off."),
    ("\"for sign-off by the delivery lead\"; don't present them to the user as settled.",
     "\"for sign-off\"; don't present them to the user as settled."),
    ("it starts from what the tools found and what the team already recorded, and the team\n"
     "adds to it as the work goes on.",
     "it starts from what the tools found and what is already recorded, and grows as\nthe work goes on."),
    (" Always write this section; with none, say \"No risks raised by the client are waiting for review\" — "
     "never that no risks are waiting, because a private one may be |\n"
     "| Last. Internal to our team — remove before sharing: Origin risk id · risk · raised by (team / AI) · status · "
     "what we found | \"Private risks\" below. Use this exact title; leave the section out when there are none |",
     " Always write this section; with none, say \"No risks raised by the client are waiting for review\" |"),
    ("Note risks the team has that the tools did not find. Private ones do not go\n"
     "  in the register (see \"Private risks\" below).", "Note recorded risks that the tools did not find."),
    ("without naming the\nperson. Private risks never appear, not even as a count or a note.", "without naming the\nperson."),
    ("If there is no completed scan, stop and ask the user to run `/scan` — this report should not be",
     "If there is no completed scan, stop and tell the user — this report should not be"),
    ("the 17 checks run before review", "the 16 checks run before review"),
    ("   Every risk from `list_risks scope=suggested` is in report 10: the client's in \"Risks waiting for\n"
     "   review\", the others in the internal section.\n",
     "   Every risk the client raised from `list_risks scope=suggested` is in report 10, \"Risks waiting for\n"
     "   review\".\n"),
    ("13. **Privacy**: no other client's name or content appears anywhere.\n"
     "14. **Private risks**: for every risk with `isSharedWithClient: false` that the client did not raise,\n"
     "    search all the reports, client versions and `viewer-data.json` for its Origin id and title. The\n"
     "    only hit allowed is the internal section of technical report 10.\n",
     "13. **Privacy**: no password, key or other secret appears anywhere.\n"),
    ("15. **Exceptions**: every rule", "14. **Exceptions**: every rule"),
    ("16. **One label per claim**: in reports", "15. **One label per claim**: in reports"),
    ("17. **Completeness gate**:", "16. **Completeness gate**:"),
    ("End `REVIEW.md` with what the delivery lead must confirm before sharing: report 6 estimates,\n"
     "report 9 scores and recommendation, any finding you could not verify, and each private risk (share it\n"
     "in Origin first, or keep it private). Remove the internal section from report 10 before the technical\n"
     "version leaves the team.",
     "End `REVIEW.md` with what a person must confirm before sharing: report 6 estimates, report 9 scores\n"
     "and recommendation, and any finding you could not verify."),
    ("The page is a file. Sharing it is the team's decision after review — do not publish it anywhere.",
     "The page is a file. Sharing it is the user's decision after review — do not publish it anywhere."),
    ("project wiki's **Business view** — the Business half of the wiki's Business / Technical switch\n"
     "(Origin staging since 2026-12-15). The layout is fixed and the same for every client; only the\n"
     "content changes, and none of it is typed by hand:",
     "project wiki's **Business view** — the Business half of the wiki's Business / Technical switch.\n"
     "The layout is fixed; only the content changes, and none of it is typed by hand:"),
    ("1. The project's wiki on staging shows", "1. The project's wiki shows"),
    (" If the `origin` connector points at an environment that has no Business\nview yet, use the page JSON from staging.", ""),
    ("- `status`: `ready`, `signoff` (awaiting the delivery lead), `in-progress`, `not-started`.",
     "- `status`: `ready`, `signoff` (awaiting sign-off), `in-progress`, `not-started`."),
    ("  letter, says it is a draft until the delivery lead signs it off, and,",
     "  letter, says it is a draft until a person signs it off, and,"),
    ("is not the client's to close: keep it in the\n  technical report's \"Not assessed\" section and log it in the "
     "findings log, not on this page.",
     "is not the client's to close: keep it in the\n  technical report's \"Not assessed\" section, not on this page."),
  ),
  "scripts/build_viewer.py": (
        ("# The team-only section of report 10 (SKILL.md, \"Private risks\"); never put on the page.\n"
         "INTERNAL_TITLE",
         "# A section with this title is never put on the page.\nINTERNAL_TITLE"),
        ("The report without its team-only section, so a shared page cannot carry risks the client may not see.",
         "The report without any section marked internal."),
    ),
  "scripts/build_viewer_data.py": (
        ("# A sentence about a limit of Origin's own tools is for the team, not the client's dashboard\n"
         "# (SKILL.md Part 7): it stays in the technical report and the findings log.\n",
         "# A sentence about a limit of Origin's own tools stays in the technical report (SKILL.md Part 7).\n"),
    ),
}

# (first words, words just after the end): everything from the first up to the second is left out.
CUTS = {
    "SKILL.md": (("**Private risks.** A risk with", "### Not assessed\nKnown vulnerabilities"),),
}

INTERNAL = (
    "our team", "the team", "delivery lead", "delivery team", "private risk", "isSharedWithClient", "staging",
    "docs-untracked", "findings log", "findings-log", "team-only", "remove before sharing", "another client",
    "other client", "an earlier assessment (", "in earlier assessments", "/scan`"
)
