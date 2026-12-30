#!/usr/bin/env python

from pathlib import Path
import xml.etree.ElementTree as ET

project_file = Path("watch_video.kdenlive")
assets_dir = Path("assets")

# Collect all resource paths referenced in the .kdenlive XML
tree = ET.parse(project_file)
referenced = set()
for prop in tree.iter("property"):
    if prop.attrib.get("name") == "resource" and prop.text:
        referenced.add(Path(prop.text).name)

# Compare against actual files in assets/
all_assets = sorted(p for p in assets_dir.rglob("*") if p.is_file())
unused = [p for p in all_assets if p.name not in referenced]

print("Unused files:")
for p in unused:
    print(" ", p)
