#!/usr/bin/env python3
"""Generate comprehensive OCR summary across all 1,500 result files."""
import json
from collections import defaultdict
from pathlib import Path

results_dir = Path("data/ocr_results")
all_files = sorted(
    f for f in results_dir.glob("*.json")
    if "batch_summary" not in f.name and "comprehensive" not in f.name
)

total = len(all_files)
errors = 0
total_blocks = 0
confidences = []
times = []
zero_block_count = 0
thai_chars_total = 0

variant_stats = defaultdict(lambda: {
    "count": 0, "blocks": 0, "confidences": [], "times": [],
    "zero_blocks": 0, "thai_chars": 0, "errors": 0,
})


def count_thai(text):
    return sum(1 for c in text if '\u0e00' <= c <= '\u0e7f')


for f in all_files:
    data = json.loads(f.read_text(encoding="utf-8"))
    variant = data.get("degradation_variant", "unknown")
    vs = variant_stats[variant]
    vs["count"] += 1

    if data.get("error"):
        errors += 1
        vs["errors"] += 1
        continue

    blocks = data.get("total_blocks", 0)
    total_blocks += blocks
    vs["blocks"] += blocks

    if blocks == 0:
        zero_block_count += 1
        vs["zero_blocks"] += 1

    conf = data.get("mean_confidence", 0)
    if blocks > 0:
        confidences.append(conf)
        vs["confidences"].append(conf)

    t = data.get("processing_time_ms", 0)
    times.append(t)
    vs["times"].append(t)

    thai = count_thai(data.get("full_text", ""))
    thai_chars_total += thai
    vs["thai_chars"] += thai

avg_conf = sum(confidences) / len(confidences) if confidences else 0
avg_blocks = total_blocks / total if total else 0
avg_time = sum(times) / len(times) if times else 0

summary = {
    "total_images": total,
    "successful": total - errors,
    "failed": errors,
    "zero_block_images": zero_block_count,
    "total_blocks_extracted": total_blocks,
    "avg_blocks_per_image": round(avg_blocks, 1),
    "avg_confidence": round(avg_conf, 4),
    "min_confidence": round(min(confidences), 4) if confidences else 0,
    "max_confidence": round(max(confidences), 4) if confidences else 0,
    "avg_processing_time_ms": round(avg_time, 1),
    "total_thai_chars": thai_chars_total,
    "by_variant": {},
}

for variant in ["clean", "medium", "severe"]:
    vs = variant_stats[variant]
    vc = vs["count"]
    if vc == 0:
        continue
    vconfs = vs["confidences"]
    summary["by_variant"][variant] = {
        "images": vc,
        "errors": vs["errors"],
        "total_blocks": vs["blocks"],
        "avg_blocks": round(vs["blocks"] / vc, 1) if vc else 0,
        "avg_confidence": round(sum(vconfs) / len(vconfs), 4) if vconfs else 0,
        "zero_block_images": vs["zero_blocks"],
        "thai_chars": vs["thai_chars"],
        "avg_time_ms": round(sum(vs["times"]) / len(vs["times"]), 1) if vs["times"] else 0,
    }

out_path = results_dir / "comprehensive_summary.json"
out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

print(f"=== OCR Comprehensive Summary ({total} images) ===")
print(f"Successful: {total - errors}/{total} ({(total-errors)/total*100:.1f}%)")
print(f"Errors: {errors}")
print(f"Zero-block images: {zero_block_count}")
print(f"Total text blocks: {total_blocks:,}")
print(f"Avg blocks/image: {avg_blocks:.1f}")
print(f"Avg confidence: {avg_conf:.4f}")
print(f"Confidence range: {min(confidences):.4f} - {max(confidences):.4f}")
print(f"Avg processing time: {avg_time:.0f} ms/image")
print(f"Total Thai characters: {thai_chars_total:,}")
print()
for variant in ["clean", "medium", "severe"]:
    vs = summary["by_variant"].get(variant, {})
    print(f"  {variant:8s}: {vs.get('images',0):4d} imgs, "
          f"{vs.get('total_blocks',0):6,} blocks, "
          f"conf={vs.get('avg_confidence',0):.4f}, "
          f"{vs.get('zero_block_images',0)} zero-block, "
          f"{vs.get('thai_chars',0):,} Thai chars")
print(f"\nSummary written to: {out_path}")
