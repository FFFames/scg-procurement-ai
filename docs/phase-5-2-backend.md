# SCG Procurement AI - Phase 5.2: HITL Review Workflow and Supabase Backend

## Overview

Backend infrastructure และ API layer สำหรับ Human-in-the-Loop (HITL) review workflow

## สิ่งที่สร้างและ Implement

### 1. Supabase Database Schema (`supabase/migrations/001_initial_schema.sql`)

**Tables:**
- `documents` - เก็บข้อมูลเอกสาร (invoice, purchase_order, receipt)
- `line_items` - เก็บ line items แต่ละรายการในเอกสาร
- `skus` - เก็บ catalog SKU/ข้อมูลผลิตภัณฑ์
- `review_actions` - Audit log สำหรับบันทึก action ทุกครั้ง

**Features:**
- Row Level Security (RLS) policies
- Realtime publication on documents & line_items
- Search indexes (gin_trgm)
- Auto update `updated_at` timestamp

### 2. API Routes

#### Document Management
- `GET /api/documents` - ดึงรายการเอกสารทั้งหมด (พร้อม filter, pagination)
  - Query params: status, page, pageSize, search, dateFrom, dateTo
- `GET /api/documents/[id]` - ดึงรายละเอียดเอกสารพร้อม line items
- `PATCH /api/documents/[id]/status` - อัปเดตสถานะเอกสาร

#### Line Item Management
- `PATCH /api/line-items/[id]` - แก้ไข line item (OCR correction, SKU matching)

#### Review & Batch Operations
- `POST /api/review/actions` - บันทึก review action ลง audit log
- `GET /api/review/statistics` - ดึงสถิติการ review
- `GET /api/review/history/[documentId]` - ดึงประวัติการ review ของเอกสาร
- `POST /api/review/batch` - Batch approve/reject เอกสารหลายใบพร้อมกัน

### 3. Service Layer (`web/lib/review-service.ts`)

**Functions:**
- `fetchDocumentQueue(filters)` - ดึงเอกสารพร้อม filter & pagination
- `fetchDocumentDetail(documentId)` - ดึงเอกสารพร้อม line items
- `logReviewAction(input)` - บันทึก audit log
- `updateDocumentStatus(documentId, newStatus, reason)` - อัปเดตสถานะเอกสาร (validates state machine)
- `updateLineItem(lineItemId, updates, reason)` - แก้ไข line item (OCR/SKU)
- `batchDocumentAction(input)` - Batch approve/reject
- `getDocumentReviewHistory(documentId)` - ดึงประวัติการ review
- `getReviewStatistics()` - ดึงสถิติการ review

### 4. State Machine (`web/lib/state-machine.ts`)

**States:**
- `pending` - เอกสารรอ review
- `under_review` - เอกสารกำลังถูก review
- `approved` - เอกสารผ่าน review
- `rejected` - เอกสารถูก reject

**Valid Transitions:**
- pending → under_review
- under_review → approved/rejected/pending
- approved → under_review
- rejected → under_review/pending

**Functions:**
- `canTransition(from, to)` - ตรวจสอบว่า transition ถูกต้องไหม
- `getNextState(currentState, action)` - ดึง state ถัดไปจาก action
- `validateTransition(from, to)` - validate พร้อม error details
- `getAvailableActions(state)` - ดึง actions ที่ทำได้ใน state นั้น

### 5. Seed Script (`scripts/seed-db.ts`, `scripts/seed-db.sh`)

สร้าง test data:
- 5 SKUs ตัวอย่าง
- 3 documents ตัวอย่าง
- 6 line items ตัวอย่าง

วิธีใช้:
```bash
cd scg-procurement-ai
source .env
./scripts/seed-db.sh
```

หรือ:
```bash
cd scg-procurement-ai
source .env
npx ts-node scripts/seed-db.ts
```

## API Examples

### ดึงรายการเอกสาร
```bash
GET /api/documents?status=pending&page=1&pageSize=20&search=ปูน
```

### ดึงรายละเอียดเอกสาร
```bash
GET /api/documents/{id}
```

### อัปเดตสถานะเอกสาร
```bash
PATCH /api/documents/{id}/status
{
  "status": "approved",
  "reason": "ทุกรายการถูกต้อง"
}
```

### แก้ไข line item
```bash
PATCH /api/line-items/{id}
{
  "item_name": "ปูนซีเมนต์ 2 ถุง",
  "sku_id": "sku-uuid-here",
  "match_status": "manual"
}
```

### Batch approve
```bash
POST /api/review/batch
{
  "document_ids": ["doc-uuid-1", "doc-uuid-2"],
  "action": "approve",
  "reason": "ผ่านการตรวจสอบ"
}
```

### ดึงสถิติ
```bash
GET /api/review/statistics
# Response:
{
  "totalDocuments": 100,
  "pending": 20,
  "under_review": 10,
  "approved": 60,
  "rejected": 10
}
```

### ดึงประวัติการ review
```bash
GET /api/review/history/{documentId}
```

## Realtime Updates

Supabase Realtime subscription enabled บน:
- `documents` table
- `line_items` table

Frontend สามารถ subscribe เพื่อรับ updates แบบ real-time

## การติดตั้งและ Run

1. ตั้งค่า environment variables:
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`

2. Run migrations (ถ้ายังไม่ได้):
   ```bash
   cd web
   # จะถูก deploy อัตโนมัติผ่าน Supabase CLI
   ```

3. Seed database:
   ```bash
   cd ..
   source .env
   ./scripts/seed-db.sh
   ```

4. Run dev server:
   ```bash
   cd web
   npm run dev
   ```

## Next Steps

- Integration กับ frontend dashboard (เริ่มใน Phase 5.1 แล้ว)
- เพิ่ม test cases สำหรับ API routes
- ปรับปรุง performance สำหรับ pagination และ search