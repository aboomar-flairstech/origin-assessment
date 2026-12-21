"""Build what we send: the skill as one file, and the Origin connection (the MCP config).

Usage:
    python -I build_package.py <out-folder> [--client]

Writes to <out-folder>/2-Skill-and-MCP:
    SKILL.md         the whole skill, with its tools stored at the end of the file
    mcp-config.json  the Origin connection
Both work in any AI app that supports MCP connections and can run Python. --client leaves out our internal rules
(client_edition.py). This folder stays the source; never edit the output.
"""

import argparse
import json
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
# "python -I" leaves the script's own folder off the import path.
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from client_edition import CUTS, EDITS, INTERNAL  # noqa: E402

ORIGIN_URL = "https://origin.aimy.flairstech.com/api/mcp"
CONNECTION = {"mcpServers": {"origin": {"type": "http", "url": ORIGIN_URL}}}
TOOLS = (
    "scripts/build_client_docx.py",
    "scripts/word_writer.py",
    "scripts/render_docx_pages.py",
    "scripts/build_viewer_data.py",
    "scripts/check_assessment.py",
    "scripts/build_viewer.py",
    "scripts/usage_note.py",
    "assets/viewer-template.html",
)
# Each tool is stored between two of these lines; UNPACK writes them back to files, next to a copy of SKILL.md,
# which build_viewer_data.py reads.
FENCE = "~~~~~~"
UNPACK = (
    "import re,tempfile,pathlib;d=pathlib.Path(tempfile.gettempdir(),'origin-assessment');"
    "t=pathlib.Path('SKILL.md').read_text(encoding='utf-8');"
    "[(d.joinpath(n).parent.mkdir(parents=True,exist_ok=True),d.joinpath(n).write_text(b,encoding='utf-8',newline=''))"
    r" for n,b in re.findall(r'^~{6}file (\S+)\n(.*?)^~{6}\n',t,re.M|re.S)+[('SKILL.md',t)]];print(d)"
)
FOLDER_NOTE = "`<skill-dir>` in the commands below is the folder that holds this file.\n"
SETUP = f"""## Set up the tools, once in each chat

Run this from the folder that holds this file, before the first script (`python3` on a Mac). It unpacks the tools
stored in Part 8 and prints their folder, which is `<skill-dir>` in the commands below:

`python -I -c "{UNPACK}"`

Part 8 is program code for this command only: don't read it, retype it or change it.
"""


def for_client(name: str, text: str) -> str:
    """The file with our internal rules left out. Stops when an edit no longer matches the source."""
    for old, new in EDITS.get(name, ()):
        if text.count(old) != 1:
            sys.exit(f"{name}: found {text.count(old)} times, expected once: {old[:70]!r}")
        text = text.replace(old, new)
    for start, end in CUTS.get(name, ()):
        if text.count(start) != 1 or end not in text[text.index(start) :]:
            sys.exit(f"{name}: cannot find the part to leave out: {start!r}")
        first = text.index(start)
        text = text[:first] + text[text.index(end, first) :]
    if name == "SKILL.md" and (left := [words for words in INTERNAL if words.lower() in text.lower()]):
        sys.exit(f"The client edition still holds internal words: {left}")
    return text


def edition(name: str, client: bool) -> str:
    """One file of the skill, for our team or for a client."""
    text = (SKILL_DIR / name).read_text(encoding="utf-8")
    return for_client(name, text) if client else text


def single_file(client: bool) -> str:
    """The whole skill as one SKILL.md: the playbook, then every tool as text."""
    playbook = edition("SKILL.md", client)
    if playbook.count(FOLDER_NOTE) != 1:
        sys.exit("SKILL.md: the line that explains <skill-dir> is missing")
    parts = [playbook.replace(FOLDER_NOTE, SETUP), "\n# Part 8 — Tools (program code, not for reading)\n"]
    for name in TOOLS:
        text = edition(name, client)
        if not text.endswith("\n") or f"\n{FENCE}" in text:
            sys.exit(f"{name}: cannot be stored in SKILL.md")
        parts.append(f"\n{FENCE}file {name}\n{text}{FENCE}\n")
    return "".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out_folder")
    parser.add_argument("--client", action="store_true", help="leave out our internal rules")
    args = parser.parse_args()
    out = Path(args.out_folder) / "2-Skill-and-MCP"
    out.mkdir(parents=True, exist_ok=True)
    (out / "SKILL.md").write_text(single_file(args.client), encoding="utf-8", newline="\n")
    (out / "mcp-config.json").write_text(json.dumps(CONNECTION, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
