#!/usr/bin/env python

from pathlib import Path
import xml.etree.ElementTree as ET

root = Path(".")
project_file = root / "musikey_iphone_video_open_license.kdenlive"
skip_names = {
    project_file.name,
    "unused_files_finder.py",
    "musikey_iphone_video_open_license_rendered_v1.mp4",
}

# Collect all resource filenames referenced in the .kdenlive XML
tree = ET.parse(project_file)
referenced = set()
for prop in tree.iter("property"):
    if prop.attrib.get("name") == "resource" and prop.text:
        referenced.add(Path(prop.text).name)

# Also peek inside any .kdenlivetitle files in case they reference images
for title_file in root.rglob("*.kdenlivetitle"):
    if title_file.name in referenced:
        try:
            title_tree = ET.parse(title_file)
            for elem in title_tree.iter("content"):
                url = elem.attrib.get("url")
                if url:
                    referenced.add(Path(url).name)
        except ET.ParseError:
            pass

# Check every file in the directory tree
all_files = sorted(
    p for p in root.rglob("*")
    if p.is_file() and p.name not in skip_names
)
unused = [p for p in all_files if p.name not in referenced]

print("Unused files:")
for p in unused:
    print(" ", p)
