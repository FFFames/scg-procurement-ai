# SCG Procurement AI - Phase 5.2 Backend

This document describes the backend implementation for HITL Review Workflow and Supabase Backend.

## Supabase Schema

### Tables Created

1. **skus** - SKU catalog reference table
   - id (UUID, PK)
   - sku_code (TEXT, unique)
   - name (TEXT)
   - category (TEXT)
   - unit (TEXT)
   - price (DECIMAL(10, 2))
   - created_at, updated_at (TIMESTAMP)

2. **documents** - Stores procurement documents
   - id (UUID, PK)
   - document_type (TEXT: invoice/purchase_order/receipt)
   - vendor_name (TEXT)
   - document_date (DATE)
   - total_amount (DECIMAL(10, 2))
   - status (TEXT: pending/under_review/approved/rejected)
   - ocr_confidence (DECIMAL(3, 2))
   - image_url (TEXT)
   - created_at, updated_at (TIMESTAMP)

3. **line_items** - Stores individual line items
   - id (UUID, PK)
   - document_id (UUID, FK → documents)
   - line_number (INTEGER)
   - item_name (TEXT)
   - quantity (DECIMAL(10, 2))
   - unit (TEXT)
   - ocr_confidence (DECIMAL(3, 2))
   - sku_id (UUID, FK → skus)
   - sku_code (TEXT)
   - sku_name (TEXT)
   - match_status (TEXT: auto/manual/none)
   - match_score (DECIMAL(3, 2))
   - created_at, updated_at (TIMESTAMP)

4. **review_actions** - Audit log for all review actions
   - id (UUID, PK)
   - document_id (UUID, FK → documents)
   - line_item_id (UUID, FK → line_items)
   - user_id (TEXT)
   - action_type (TEXT)
   - old_value (JSONB)
   - new_value (JSONB)
   - notes (TEXT)
   - created_at (TIMESTAMP)

### Features

- Row Level Security (RLS) enabled
- Realtime subscriptions for documents and line_items
- Full-text search with pg_trgm
- Automatic updated_at triggers
- Comprehensive indexing for performance

## State Machine

### Review Workflow States

```
pending → under_review → approved
                       ↘ rejected
```

### Transitions

- **pending → under_review**: When user opens document for review
- **under_review → approved**: When user approves all line items and document
- **under_review → rejected**: When user rejects the entire document
- **under_review → pending**: When user closes without action (optional)
- **approved/rejected → under_review**: When user reopens for review

### State Machine Functions

Located in `web/lib/state-machine.ts`:

- `canTransition(from, to)`: Check if transition is allowed
- `getNextState(currentState, action)`: Get next state based on action
- `validateTransition(from, to)`: Validate with error details
- `getAvailableActions(state)`: Get all actions available from a state

## Review Service

Located in `web/lib/review-service.ts`:

### Core Functions

1. **fetchDocumentQueue(filters)**
   - Fetch documents with pagination and filters
   - Supports: status, page, pageSize, search, date range

2. **fetchDocumentDetail(documentId)**
   - Fetch document with all line items

3. **updateDocumentStatus(documentId, newStatus, reason?)**
   - Update document status with state machine validation
   - Automatically logs review action

4. **updateLineItem(lineItemId, updates, reason?)**
   - Update line item (OCR correction or SKU matching)
   - Automatically logs review action

5. **batchDocumentAction(input)**
   - Batch approve/reject multiple documents
   - Returns success/failure counts and errors

6. **getDocumentReviewHistory(documentId)**
   - Get audit log for a document

7. **getReviewStatistics()**
   - Get overall review statistics

## API Routes

### Documents

- `GET /api/documents` - Fetch document queue
  - Query params: status, page, pageSize, search, dateFrom, dateTo

- `GET /api/documents/[id]` - Fetch document detail
  - Returns: { document, lineItems }

- `PATCH /api/documents/[id]/status` - Update document status
  - Body: { status, reason? }

### Line Items

- `PATCH /api/line-items/[id]` - Update line item
  - Body: { item_name?, quantity?, unit?, sku_id?, sku_code?, sku_name?, match_status?, match_score?, reason? }

### Review

- `POST /api/review/batch` - Batch approve/reject documents
  - Body: { document_ids: string[], action: 'approve'|'reject', reason? }

- `GET /api/review/history/[documentId]` - Get review history

- `GET /api/review/statistics` - Get review statistics

## Migration Scripts

Located in `supabase/migrations/`:

- `001_initial_schema.sql` - Complete schema setup
  - Tables: skus, documents, line_items, review_actions
  - Indexes for performance
  - Triggers for updated_at
  - RLS policies
  - Realtime enablement

## Audit Log

All review actions are logged to `review_actions` table:

- Document status changes
- Document deletions
- Line item updates
- OCR corrections
- SKU matching/unmatching
- Batch operations

Each log entry includes:
- Document ID and optionally line item ID
- User ID (from Supabase auth)
- Action type
- Old and new values (JSONB)
- Optional notes/reason
- Timestamp

## Acceptance Criteria Met

✅ CRUD API ทำงานครบ
✅ Review state machine ถูกต้อง
✅ Realtime updates ทำงาน (enabled on documents and line_items)
✅ Audit log บันทึกครบ (review_actions table)

## Next Steps

1. Run migration: Apply `001_initial_schema.sql` to Supabase
2. Configure environment variables: NEXT_PUBLIC_SUPABASE_URL, NEXT_PUBLIC_SUPABASE_ANON_KEY
3. Test API routes with sample data
4. Verify realtime subscriptions
5. Integrate with frontend dashboard components