
import json
import re
from pathlib import Path
from collections import Counter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROTOCOL_DIR = PROJECT_ROOT / "data" / "protocols"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_FILE = OUTPUT_DIR / "protocol_sections.json"

LEAF_PATTERN = re.compile(
    r"^###\s+([A-Z]{2,5}-\d+(?:\.\d+)?)\s+(.+?)\s*$"
)

PARENT_PATTERN = re.compile(
    r"^##\s+([A-Z]{2,5}-\d+)\s+(.+?)\s*$"
)


def parse_protocol(file_path):
    lines = file_path.read_text(encoding="utf-8-sig").splitlines()

    sections = []
    parent_id = None
    parent_title = None
    current = None

    def save_current():
        nonlocal current

        if current is not None:
            current["text"] = "\n".join(
                current.pop("_lines")
            ).strip()
            sections.append(current)
            current = None

    for line_number, line in enumerate(lines, start=1):

        # Check leaf headings FIRST.
        leaf_match = LEAF_PATTERN.match(line)

        if leaf_match:
            save_current()

            current = {
                "section_id": leaf_match.group(1),
                "title": leaf_match.group(2).strip(),
                "parent_id": parent_id,
                "parent_title": parent_title,
                "source_file": file_path.name,
                "source_line": line_number,
                "_lines": []
            }
            continue

        # Then check parent headings.
        parent_match = PARENT_PATTERN.match(line)

        if parent_match:
            save_current()
            parent_id = parent_match.group(1)
            parent_title = parent_match.group(2).strip()
            continue

        # Other headings terminate the current section.
        if line.startswith("#"):
            save_current()
            continue

        # Preserve all content belonging to the current leaf.
        if current is not None:
            current["_lines"].append(line)

    save_current()
    return sections


def main():
    if not PROTOCOL_DIR.exists():
        raise FileNotFoundError(PROTOCOL_DIR)

    files = sorted(PROTOCOL_DIR.glob("*.md"))

    if len(files) != 9:
        print(f"WARNING: Expected 9 protocol files, found {len(files)}")

    all_sections = []

    for file_path in files:
        parsed = parse_protocol(file_path)
        all_sections.extend(parsed)
        print(f"{file_path.name}: {len(parsed)} sections")

    ids = [s["section_id"] for s in all_sections]
    counts = Counter(ids)
    duplicates = [sid for sid, count in counts.items() if count > 1]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with OUTPUT_FILE.open("w", encoding="utf-8") as f:
        json.dump(all_sections, f, ensure_ascii=False, indent=2)

    print("\n========== PARSER REPORT ==========")
    print("Protocol files:", len(files))
    print("Total leaf sections:", len(all_sections))
    print("Unique IDs:", len(set(ids)))
    print("Duplicate IDs:", duplicates)
    print("Output:", OUTPUT_FILE)

    if duplicates:
        raise ValueError("Duplicate section IDs detected.")

    if len(all_sections) == 107:
        print("\nSUCCESS: All 107 sections extracted.")
    else:
        print(
            f"\nWARNING: Extracted {len(all_sections)}, "
            "expected 107. Further inspection required."
        )


if __name__ == "__main__":
    main()
