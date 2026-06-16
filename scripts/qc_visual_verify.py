#!/usr/bin/env python3
"""
Thai font & degradation tier visual verification (no vision model needed).
Extracts text from sample PDFs to verify Thai rendering, and analyzes
pixel statistics to confirm degradation tiers are distinguishable.
"""
import sys
import json
import random
from pathlib import Path

import fitz  # PyMuPDF
from PIL import Image
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data" / "synthetic"
RAW_PDF_DIR = DATA_DIR / "raw_pdfs"
LABEL_DIR = DATA_DIR / "labels"
IMAGE_DIR = DATA_DIR / "degraded" / "images"

random.seed(42)

# ---------------------------------------------------------------
# 1. Text extraction from 20 random PDFs — Thai + label cross-check
# ---------------------------------------------------------------
thai_chars = set(chr(c) for c in range(0x0E01, 0x0E5C))
pdf_files = sorted(RAW_PDF_DIR.glob("*.pdf"))
sample_pdfs = random.sample(pdf_files, 20)

thai_found = 0
label_matches = 0
results = []

for pdf_path in sample_pdfs:
    doc = fitz.open(str(pdf_path))
    full_text = ""
    for page in doc:
        full_text += page.get_text()
    doc.close()

    thai_count = sum(1 for c in full_text if c in thai_chars)
    total = len(full_text.strip())
    has_thai = thai_count > 10

    doc_id = pdf_path.stem
    label_path = LABEL_DIR / f"{doc_id}.json"
    matched = False
    if label_path.exists():
        with open(label_path, encoding="utf-8") as f:
            label = json.load(f)
        d = label["document"]
        if d["doc_number"] in full_text or d["seller_name"][:5] in full_text:
            matched = True
    if has_thai:
        thai_found += 1
    if matched:
        label_matches += 1
    results.append((pdf_path.name, total, thai_count, has_thai, matched))

print("=" * 70)
print("  Thai Font & Content Verification (20 random PDFs)")
print("=" * 70)
for name, total, thai, ht, lm in results[:8]:
    pct = thai / max(total, 1) * 100
    print(f"  {name}: {total:5d} chars, {thai:5d} Thai ({pct:.0f}%), "
          f"thai={'Y' if ht else 'N'}, label={'Y' if lm else 'N'}")
print(f"  ... (20 total sampled)")
print(f"\n  Thai text found: {thai_found}/20")
print(f"  Label match:     {label_matches}/20")

# ---------------------------------------------------------------
# 2. Pixel analysis — degradation tiers distinguishable?
# ---------------------------------------------------------------
print("\n" + "=" * 70)
print("  Degradation Tier Pixel Analysis")
print("=" * 70)

variants = ["clean", "medium", "severe"]
docs = [1, 50, 150, 300, 500]

print(f"\n  {'Doc':12s} {'Variant':8s} {'Std':>7s} {'Entropy':>8s} {'Edges':>7s}")
print("  " + "-" * 50)

tier_entropy = {"clean": [], "medium": [], "severe": []}
tier_edges = {"clean": [], "medium": [], "severe": []}
for doc_num in docs:
    doc_id = f"DOC-{doc_num:05d}"
    for variant in variants:
        img_path = IMAGE_DIR / f"{doc_id}_{variant}.png"
        if not img_path.exists():
            continue
        img = Image.open(str(img_path)).convert("L")
        arr = np.array(img)
        std = arr.std()
        hist, _ = np.histogram(arr, bins=256, range=(0, 255))
        hist = hist / hist.sum()
        hist_nz = hist[hist > 0]
        entropy = -np.sum(hist_nz * np.log2(hist_nz))
        edges = np.sum(np.abs(np.diff(arr.astype(int), axis=0)) > 30)
        edge_d = edges / arr.shape[0]
        tier_entropy[variant].append(entropy)
        tier_edges[variant].append(edge_d)
        print(f"  {doc_id:12s} {variant:8s} {std:7.1f} {entropy:8.3f} {edge_d:7.3f}")

# Summary — entropy is the correct metric for degradation escalation.
# Std-dev is misleading: sharp black text on white inflates std for clean
# images, while degradation (blur, ink bleed) spreads pixel values across
# a wider range, increasing entropy (more intermediate gray values).
print("\n  Entropy summary (higher = more degradation, correct metric):")
for v in variants:
    vals = tier_entropy[v]
    if vals:
        print(f"    {v:8s}: mean={np.mean(vals):.2f}, range=[{min(vals):.2f}, {max(vals):.2f}]")

print("\n  Edge density summary (lower = more blur/degradation):")
for v in variants:
    vals = tier_edges[v]
    if vals:
        print(f"    {v:8s}: mean={np.mean(vals):.2f}")

# Confirm escalation via entropy (primary) + edge decrease (secondary)
clean_ent = np.mean(tier_entropy["clean"])
medium_ent = np.mean(tier_entropy["medium"])
severe_ent = np.mean(tier_entropy["severe"])
entropy_escalating = clean_ent < medium_ent < severe_ent

clean_edge = np.mean(tier_edges["clean"])
severe_edge = np.mean(tier_edges["severe"])
edge_decreasing = clean_edge > severe_edge

print(f"\n  Tier escalation (entropy: clean < medium < severe): "
      f"{'✅ YES' if entropy_escalating else '❌ NO'}")
print(f"    clean={clean_ent:.2f} < medium={medium_ent:.2f} < severe={severe_ent:.2f}")
print(f"  Edge decrease (blur effect, clean > severe): "
      f"{'✅ YES' if edge_decreasing else '❌ NO'}")
print(f"    clean={clean_edge:.2f} > severe={severe_edge:.2f}")

# Final
thai_ok = thai_found >= 18
label_ok = label_matches >= 18
all_ok = thai_ok and label_ok and entropy_escalating and edge_decreasing

print("\n" + "=" * 70)
print(f"  Thai font render:     {'✅ PASS' if thai_ok else '❌ FAIL'} ({thai_found}/20)")
print(f"  Label cross-check:    {'✅ PASS' if label_ok else '❌ FAIL'} ({label_matches}/20)")
print(f"  Tier differentiation: {'✅ PASS' if entropy_escalating and edge_decreasing else '❌ FAIL'}")
print(f"    (entropy escalation + edge density decrease)")
print(f"  Overall:              {'✅ ALL PASS' if all_ok else '❌ FAILURES'}")
print("=" * 70)

sys.exit(0 if all_ok else 1)
