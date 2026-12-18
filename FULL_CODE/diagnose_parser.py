import json
from pathlib import Path
from collections import Counter

path = Path("data/processed/protocol_sections.json")
sections = json.loads(path.read_text(encoding="utf-8"))

print("Extracted sections:", len(sections))
print("Unique IDs:", len(set(s["section_id"] for s in sections)))

print("\nSections by document:")
counts = Counter(s["source_file"] for s in sections)

for filename, count in sorted(counts.items()):
    print(f"{filename}: {count}")

print("\nExtracted IDs:")
for section in sections:
    print(f'{section["section_id"]} - {section["title"]}')
