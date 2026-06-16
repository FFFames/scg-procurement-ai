#!/usr/bin/env python3
"""
Phase 3.4: OCR & Thai Text Parsing Validation & QC
Computes: OCR CAR, Table extraction accuracy, Entity extraction precision/recall,
          Thai text garbling check, variant comparison.
Writes: docs/phase3_qc_report.md + data/phase3_qc_metrics.json
"""
import json, os, re, glob, unicodedata
from collections import defaultdict
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABELS_DIR = f"{PROJECT}/data/synthetic/labels"
OCR_DIR = f"{PROJECT}/data/ocr_results"
ENTITY_DIR = f"{PROJECT}/data/entity_results"
TABLE_DIR = f"{PROJECT}/data/table_results"
DOCS_DIR = f"{PROJECT}/docs"
VARIANTS = ["clean", "medium", "severe"]

os.makedirs(DOCS_DIR, exist_ok=True)


def levenshtein(s1, s2):
    if len(s1) < len(s2):
        return levenshtein(s2, s1)
    if len(s2) == 0:
        return len(s1)
    prev = list(range(len(s2) + 1))
    for i, c1 in enumerate(s1):
        curr = [i + 1]
        for j, c2 in enumerate(s2):
            ins = prev[j + 1] + 1
            dele = curr[j] + 1
            sub = prev[j] + (c1 != c2)
            curr.append(min(ins, dele, sub))
        prev = curr
    return prev[-1]


def char_accuracy(pred, truth):
    """CAR = 1 - edit_distance / max(len(truth), len(pred))"""
    if truth is None or pred is None:
        return 0.0
    pred_s = str(pred).strip()
    truth_s = str(truth).strip()
    if len(truth_s) == 0 and len(pred_s) == 0:
        return 1.0
    if len(truth_s) == 0:
        return 0.0
    ed = levenshtein(pred_s, truth_s)
    return 1.0 - (ed / max(len(truth_s), len(pred_s), 1))


def field_match(pred, truth, tol=0.02):
    if pred is None and truth is None:
        return True
    if pred is None or truth is None:
        return False
    if isinstance(truth, (float, int)):
        try:
            return abs(float(pred) - float(truth)) < tol
        except (ValueError, TypeError):
            return False
    return str(pred).strip() == str(truth).strip()


def check_thai_garbling(text):
    """Check for mojibake / garbled Thai text patterns."""
    if not text:
        return True, "empty"
    if '\ufffd' in text:
        return False, "replacement_char"
    if '\x00' in text:
        return False, "null_bytes"
    for c in text:
        if unicodedata.category(c).startswith('C') and c not in '\n\r\t':
            return False, "control_chars"
    mojibake_markers = ['\u00e0\u00b8', '\u00e0\u00b9', '\u00c3\u00a0', '\u00c3\u00a9', '\u00c3\u00a8']
    for m in mojibake_markers:
        if m in text:
            return False, "mojibake"
    return True, "ok"


def load_labels():
    labels = {}
    for f in sorted(glob.glob(f"{LABELS_DIR}/*.json")):
        with open(f) as fh:
            d = json.load(fh)
            labels[d["doc_id"]] = d["document"]
    return labels


def eval_entity_extraction(labels):
    """Entity extraction precision/recall/F1 per variant."""
    entity_fields = ["tax_id", "doc_number", "doc_type", "document_date",
                     "due_date", "subtotal", "vat_amount", "grand_total", "company_name"]

    field_map = {
        "tax_id": ["seller_tax_id"],
        "doc_number": ["doc_number"],
        "doc_type": ["doc_type"],
        "document_date": ["doc_date"],
        "due_date": ["due_date"],
        "subtotal": ["subtotal"],
        "vat_amount": ["vat_amount"],
        "grand_total": ["grand_total"],
        "company_name": ["seller_name"],
    }

    out = {}
    for variant in VARIANTS:
        tp = defaultdict(int)
        fp = defaultdict(int)
        fn = defaultdict(int)
        correct = defaultdict(int)
        total = 0

        for doc_id, gt_doc in sorted(labels.items()):
            entity_file = f"{ENTITY_DIR}/{doc_id}_{variant}_entities.json"
            if not os.path.exists(entity_file):
                continue
            total += 1
            with open(entity_file) as fh:
                ent = json.load(fh)

            for field in entity_fields:
                gt_value = None
                for gt_field in field_map.get(field, [field]):
                    if gt_field in gt_doc:
                        gt_value = gt_doc[gt_field]
                        break

                pred_value = None
                if field in ent and ent[field] is not None:
                    pred_value = ent[field].get("value") if isinstance(ent[field], dict) else ent[field]

                if gt_value is not None and pred_value is not None:
                    if field_match(pred_value, gt_value):
                        tp[field] += 1
                        correct[field] += 1
                    else:
                        fp[field] += 1
                        fn[field] += 1
                elif gt_value is not None and (pred_value is None or pred_value == ""):
                    fn[field] += 1
                elif gt_value is None and pred_value is not None:
                    fp[field] += 1

        field_stats = {}
        for field in entity_fields:
            precision = tp[field] / (tp[field] + fp[field]) if (tp[field] + fp[field]) > 0 else 0.0
            recall = tp[field] / (tp[field] + fn[field]) if (tp[field] + fn[field]) > 0 else 0.0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
            field_stats[field] = {
                "precision": round(precision, 4),
                "recall": round(recall, 4),
                "f1": round(f1, 4),
                "tp": tp[field],
                "fp": fp[field],
                "fn": fn[field],
                "accuracy": round(correct[field] / total, 4) if total > 0 else 0.0
            }

        total_tp = sum(tp.values())
        total_fp = sum(fp.values())
        total_fn = sum(fn.values())
        overall_prec = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0
        overall_rec = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0
        overall_f1 = 2 * overall_prec * overall_rec / (overall_prec + overall_rec) if (overall_prec + overall_rec) > 0 else 0

        out[variant] = {
            "total_docs": total,
            "fields": field_stats,
            "overall_precision": round(overall_prec, 4),
            "overall_recall": round(overall_rec, 4),
            "overall_f1": round(overall_f1, 4),
        }
    return out


def eval_ocr_car(labels):
    """OCR Character Accuracy Rate via field-level comparison."""
    car_fields = ["seller_tax_id", "doc_number", "doc_type", "doc_date",
                  "due_date", "subtotal", "vat_amount", "grand_total", "seller_name"]

    entity_field_map = {
        "seller_tax_id": "tax_id",
        "doc_number": "doc_number",
        "doc_type": "doc_type",
        "doc_date": "document_date",
        "due_date": "due_date",
        "subtotal": "subtotal",
        "vat_amount": "vat_amount",
        "grand_total": "grand_total",
        "seller_name": "company_name",
    }

    out = {}
    for variant in VARIANTS:
        car_scores = defaultdict(list)
        total = 0

        for doc_id, gt_doc in sorted(labels.items()):
            entity_file = f"{ENTITY_DIR}/{doc_id}_{variant}_entities.json"
            if not os.path.exists(entity_file):
                continue
            total += 1
            with open(entity_file) as fh:
                ent = json.load(fh)

            for gt_field, ent_field in entity_field_map.items():
                gt_val = gt_doc.get(gt_field)
                pred_val = None
                if ent_field in ent and ent[ent_field] is not None:
                    pred_val = ent[ent_field].get("value") if isinstance(ent[ent_field], dict) else ent[ent_field]
                if gt_val is not None:
                    car = char_accuracy(pred_val, gt_val)
                    car_scores[gt_field].append(car)

        field_cars = {}
        all_cars = []
        for field in car_fields:
            scores = car_scores.get(field, [])
            if scores:
                mean_car = sum(scores) / len(scores)
                field_cars[field] = round(mean_car, 4)
                all_cars.extend(scores)
            else:
                field_cars[field] = 0.0

        overall_car = sum(all_cars) / len(all_cars) if all_cars else 0.0

        out[variant] = {
            "total_docs": total,
            "field_car": field_cars,
            "overall_car": round(overall_car, 4),
            "min_car": round(min(all_cars), 4) if all_cars else 0.0,
            "max_car": round(max(all_cars), 4) if all_cars else 0.0,
        }
    return out


def eval_table_extraction(labels):
    """Table extraction: row/column accuracy against ground-truth items."""
    out = {}
    for variant in VARIANTS:
        row_count_match = 0
        col_count_match = 0
        total = 0
        cell_accuracy = defaultdict(list)
        sku_match_rate = []
        price_accuracy = []
        total_accuracy = []
        qty_accuracy = []

        for doc_id, gt_doc in sorted(labels.items()):
            table_file = f"{TABLE_DIR}/{doc_id}_{variant}.json"
            if not os.path.exists(table_file):
                continue
            total += 1
            with open(table_file) as fh:
                table_data = json.load(fh)

            gt_items = gt_doc.get("items", [])
            gt_rows = len(gt_items)

            tables = table_data.get("tables", [])
            if not tables:
                continue

            table = tables[0]
            data_rows = [r for r in table.get("rows", []) if not r.get("is_header", False)]

            if len(data_rows) == gt_rows:
                row_count_match += 1

            # Check column count (expected: sku, name, quantity, unit, unit_price, total = 6)
            for row in table.get("rows", []):
                if not row.get("is_header", False):
                    continue
                expected_cols = 6
                if len(row.get("cells", [])) == expected_cols:
                    col_count_match += 1
                break

            # Build a cell lookup: row_index -> col_index -> text
            cell_lookup = {}
            for row in data_rows:
                ri = row.get("row_index", 0)
                cell_lookup[ri] = {}
                for cell in row.get("cells", []):
                    ci = cell.get("col_index", 0)
                    cell_lookup[ri][ci] = cell.get("text", "")

            # Map columns: 0=sku, 1=name, 2=quantity, 3=unit, 4=unit_price, 5=total
            col_map = {0: "sku", 1: "name", 2: "quantity", 3: "unit", 4: "unit_price", 5: "total"}

            # Match rows by position (row_index-1 maps to items[idx])
            for ri, cells in cell_lookup.items():
                item_idx = ri - 1  # row_index 0 is header
                if item_idx < 0 or item_idx >= len(gt_items):
                    continue
                gt_item = gt_items[item_idx]

                for ci, field in col_map.items():
                    if ci not in cells:
                        continue
                    pred_text = cells[ci].strip()
                    gt_val = gt_item.get(field)

                    if gt_val is not None:
                        if isinstance(gt_val, (float, int)):
                            # Strip commas from numbers
                            pred_clean = pred_text.replace(",", "")
                            try:
                                pred_float = float(pred_clean)
                                car = 1.0 if abs(pred_float - float(gt_val)) < 0.02 else char_accuracy(pred_clean, str(gt_val))
                            except ValueError:
                                car = char_accuracy(pred_text, str(gt_val))
                        else:
                            car = char_accuracy(pred_text, str(gt_val))
                        cell_accuracy[field].append(car)

                        if field == "sku":
                            sku_match_rate.append(1.0 if pred_text == gt_val else 0.0)
                        elif field == "unit_price":
                            try:
                                price_accuracy.append(1.0 if abs(float(pred_text.replace(",", "")) - float(gt_val)) < 0.02 else 0.0)
                            except ValueError:
                                price_accuracy.append(0.0)
                        elif field == "total":
                            try:
                                total_accuracy.append(1.0 if abs(float(pred_text.replace(",", "")) - float(gt_val)) < 0.02 else 0.0)
                            except ValueError:
                                total_accuracy.append(0.0)
                        elif field == "quantity":
                            try:
                                qty_accuracy.append(1.0 if abs(float(pred_text) - float(gt_val)) < 0.02 else 0.0)
                            except ValueError:
                                qty_accuracy.append(0.0)

        field_cell_car = {}
        for field, scores in cell_accuracy.items():
            field_cell_car[field] = round(sum(scores) / len(scores), 4) if scores else 0.0

        out[variant] = {
            "total_docs": total,
            "row_count_match_rate": round(row_count_match / total, 4) if total > 0 else 0.0,
            "col_count_match_rate": round(col_count_match / total, 4) if total > 0 else 0.0,
            "cell_car": field_cell_car,
            "sku_match_rate": round(sum(sku_match_rate) / len(sku_match_rate), 4) if sku_match_rate else 0.0,
            "unit_price_accuracy": round(sum(price_accuracy) / len(price_accuracy), 4) if price_accuracy else 0.0,
            "total_accuracy": round(sum(total_accuracy) / len(total_accuracy), 4) if total_accuracy else 0.0,
            "quantity_accuracy": round(sum(qty_accuracy) / len(qty_accuracy), 4) if qty_accuracy else 0.0,
        }
    return out


def eval_thai_garbling(labels):
    """Check Thai text rendering — no garbled/mojibake output."""
    out = {}
    for variant in VARIANTS:
        total = 0
        clean_count = 0
        garbled_count = 0
        garbled_samples = []
        thai_char_count = 0
        docs_with_thai = 0

        for doc_id, gt_doc in sorted(labels.items()):
            ocr_file = f"{OCR_DIR}/{doc_id}_{variant}.json"
            if not os.path.exists(ocr_file):
                continue
            total += 1
            with open(ocr_file) as fh:
                ocr_data = json.load(fh)

            has_thai = False
            for page in ocr_data.get("pages", []):
                for block in page.get("blocks", []):
                    text = block.get("text", "")
                    # Check for Thai characters (U+0E00–U+0E7F)
                    for c in text:
                        if '\u0e00' <= c <= '\u0e7f':
                            has_thai = True
                            thai_char_count += 1

                    ok, reason = check_thai_garbling(text)
                    if not ok and len(garbled_samples) < 3:
                        garbled_samples.append({"doc_id": doc_id, "reason": reason, "text_snippet": text[:80]})
                    if not ok:
                        garbled_count += 1
                        break

            if has_thai:
                docs_with_thai += 1

            # Check at doc level
            full_text = ocr_data.get("full_text", "")
            if full_text:
                ok, _ = check_thai_garbling(full_text)
            else:
                ok = True
            if ok:
                clean_count += 1

        out[variant] = {
            "total_docs": total,
            "docs_with_thai_text": docs_with_thai,
            "thai_char_total": thai_char_count,
            "clean_docs": clean_count,
            "garbled_docs": garbled_count,
            "garble_rate": round(garbled_count / total, 4) if total > 0 else 0.0,
            "garbled_samples": garbled_samples,
        }
    return out


def main():
    print("Loading ground-truth labels...")
    labels = load_labels()
    print(f"  {len(labels)} labels loaded")

    print("\n[1/4] Entity Extraction P/R/F1...")
    entity_res = eval_entity_extraction(labels)
    for v in VARIANTS:
        r = entity_res[v]
        print(f"  [{v}] P={r['overall_precision']:.3f} R={r['overall_recall']:.3f} F1={r['overall_f1']:.3f}")

    print("\n[2/4] OCR Character Accuracy Rate (CAR)...")
    ocr_res = eval_ocr_car(labels)
    for v in VARIANTS:
        r = ocr_res[v]
        print(f"  [{v}] CAR={r['overall_car']:.3f} (range {r['min_car']:.3f}-{r['max_car']:.3f})")

    print("\n[3/4] Table Extraction Accuracy...")
    table_res = eval_table_extraction(labels)
    for v in VARIANTS:
        r = table_res[v]
        print(f"  [{v}] RowMatch={r['row_count_match_rate']:.3f} SkuMatch={r['sku_match_rate']:.3f} PriceAcc={r['unit_price_accuracy']:.3f}")

    print("\n[4/4] Thai Text Garbling Check...")
    garble_res = eval_thai_garbling(labels)
    for v in VARIANTS:
        r = garble_res[v]
        print(f"  [{v}] GarbleRate={r['garble_rate']:.4f} ThaiChars={r['thai_char_total']} CleanDocs={r['clean_docs']}/{r['total_docs']}")

    # Save raw metrics JSON
    all_metrics = {
        "generated_at": datetime.now().isoformat(),
        "total_docs": len(labels),
        "entity_extraction": entity_res,
        "ocr_car": ocr_res,
        "table_extraction": table_res,
        "thai_garbling": garble_res,
    }
    metrics_path = f"{PROJECT}/data/phase3_qc_metrics.json"
    with open(metrics_path, "w") as f:
        json.dump(all_metrics, f, indent=2, ensure_ascii=False)
    print(f"\nMetrics saved to {metrics_path}")

    return all_metrics


if __name__ == "__main__":
    metrics = main()
