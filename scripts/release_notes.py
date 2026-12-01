"""Extract a version's release notes from the project changelog."""

import argparse
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def extract_release_notes(changelog: str, tag: str) -> str:
    """Return a dated version section with its referenced link definitions."""
    version = tag.removeprefix("v")
    heading = re.compile(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}\s*$")
    lines = changelog.splitlines()
    starts = [index for index, line in enumerate(lines) if heading.fullmatch(line)]
    if len(starts) != 1:
        raise ValueError(f"Expected exactly one dated changelog section for {tag}.")

    section: list[str] = []
    for line in lines[starts[0] + 1 :]:
        if re.match(r"^##\s", line) or re.match(r"^\[[^\]]+\]:", line):
            break
        section.append(line)
    if not any(re.match(r"^\s*[-*]\s+\S", line) for line in section):
        raise ValueError(f"The changelog section for {tag} has no entries.")
    notes = "\n".join(section).strip()
    referenced_links: list[str] = []
    for line in lines:
        definition = re.match(r"^\[([^\]]+)\]:\s+\S", line)
        if definition and re.search(
            rf"\[{re.escape(definition.group(1))}\](?!\()", notes, re.IGNORECASE
        ):
            referenced_links.append(line)
    if referenced_links:
        notes += "\n\n" + "\n".join(referenced_links)
    return notes + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    changelog = (PROJECT_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    args.output.write_text(extract_release_notes(changelog, args.tag), encoding="utf-8")


if __name__ == "__main__":
    main()
