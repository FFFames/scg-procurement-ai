#!/usr/bin/env python3
"""Verify degradation pipeline output."""
import json
import sys
from pathlib import Path
from collections import Counter

output_dir = Path("data/synthetic/degraded")
images = sorted((output_dir / "images").glob("*.png"))
metas = sorted((output_dir / "metadata").glob("*.json"))

print(f"Images:   {len(images)}")
print(f"Metadata: {len(metas)}")
print(f"Mapping:  {(output_dir / 'mapping.json').exists()}")

with open(output_dir / "mapping.json") as f:
    mapping = json.load(f)

print(f"\ntotal_pdfs:   {mapping['total_pdfs']}")
print(f"total_images: {mapping['total_images']}")
print(f"variants:     {mapping['variants']}")
print(f"dpi:          {mapping['dpi']}")
print(f"records:      {len(mapping['records'])}")

variant_counts = Counter(r['variant'] for r in mapping['records'])
print(f"\nVariant breakdown: {dict(variant_counts)}")

doc_ids = set(r['doc_id'] for r in mapping['records'])
print(f"Unique doc_ids: {len(doc_ids)}")

# Check disk files exist for every record
missing_img = sum(1 for r in mapping['records']
                  if not (output_dir / "images" / r['image_filename']).exists())
missing_meta = sum(1 for r in mapping['records']
                   if not (output_dir / "metadata" / r['metadata_filename']).exists())
print(f"Missing images on disk:  {missing_img}")
print(f"Missing metadata on disk: {missing_meta}")

# Applied degradations per variant
for variant in ['clean', 'medium', 'severe']:
    subset = [r for r in mapping['records'] if r['variant'] == variant]
    applied_sets = [tuple(sorted(r['applied_degradations'])) for r in subset]
    most_common = Counter(applied_sets).most_common(3)
    print(f"\n{variant} ({len(subset)} images), top applied combos:")
    for degradations, count in most_common:
        print(f"  {count:4d}x  {list(degradations)}")

dims = set((r['image_width'], r['image_height']) for r in mapping['records'])
print(f"\nImage dimensions: {dims}")

# Spot check
with open(output_dir / "metadata" / "DOC-00001_severe.json") as f:
    sample = json.load(f)
print(f"\nSample (DOC-00001_severe):")
print(f"  applied: {sample['applied_degradations']}")
print(f"  seed: {sample['seed']}")
print(f"  size: {sample['image_width']}x{sample['image_height']}")

ok = (missing_img == 0 and missing_meta == 0
      and len(images) >= 1500 and len(doc_ids) == 500)
print(f"\n{'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'}")
sys.exit(0 if ok else 1)
