# SCG Procurement AI - API Documentation

## Base URL
```
http://localhost:3000/api
```

## Authentication
All API endpoints require Supabase authentication. Include the `Authorization` header with a valid JWT token:
```
Authorization: Bearer <your-jwt-token>
```

## Documents API

### GET /api/documents
Fetch document queue with pagination and filters.

**Query Parameters:**
- `status` (optional): `'pending' | 'under_review' | 'approved' | 'rejected' | 'all'` (default: 'pending')
- `page` (optional): number (default: 1)
- `pageSize` (optional): number (default: 20)
- `search` (optional): string (search by vendor name or document type)
- `dateFrom` (optional): string (ISO date format: YYYY-MM-DD)
- `dateTo` (optional): string (ISO date format: YYYY-MM-DD)

**Response:**
```json
{
  "documents": [
    {
      "id": "uuid",
      "document_type": "invoice",
      "vendor_name": "Thai Cement Company",
      "document_date": "2024-01-15",
      "total_amount": 45000.00,
      "status": "pending",
      "ocr_confidence": 0.92,
      "image_url": "https://...",
      "created_at": "2024-01-15T10:00:00Z",
      "updated_at": "2024-01-15T10:00:00Z"
    }
  ],
  "total": 100
}
```

### GET /api/documents/[id]
Fetch document detail with line items.

**Response:**
```json
{
  "document": {
    "id": "uuid",
    "document_type": "invoice",
    "vendor_name": "Thai Cement Company",
    "document_date": "2024-01-15",
    "total_amount": 45000.00,
    "status": "under_review",
    "ocr_confidence": 0.92,
    "image_url": "https://...",
    "created_at": "2024-01-15T10:00:00Z",
    "updated_at": "2024-01-15T10:00:00Z"
  },
  "lineItems": [
    {
      "id": "uuid",
      "document_id": "uuid",
      "line_number": 1,
      "item_name": "Portland Cement 50kg",
      "quantity": 100.0,
      "unit": "bag",
      "ocr_confidence": 0.95,
      "sku_id": "uuid",
      "sku_code": "CMT-001",
      "sku_name": "Portland Cement 50kg",
      "match_status": "auto",
      "match_score": 0.94,
      "created_at": "2024-01-15T10:00:00Z",
      "updated_at": "2024-01-15T10:00:00Z"
    }
  ]
}
```

### PATCH /api/documents/[id]/status
Update document status with state machine validation.

**Request Body:**
```json
{
  "status": "approved",
  "reason": "All line items reviewed and matched"
}
```

**Response:**
```json
{
  "success": true
}
```

**Error Response:**
```json
{
  "error": "Failed to update document status",
  "message": "Invalid transition from under_review to approved"
}
```

## Line Items API

### PATCH /api/line-items/[id]
Update line item (OCR correction or SKU matching).

**Request Body:**
```json
{
  "item_name": "Portland Cement 50kg",
  "quantity": 100.0,
  "unit": "bag",
  "sku_id": "uuid",
  "sku_code": "CMT-001",
  "sku_name": "Portland Cement 50kg",
  "match_status": "manual",
  "match_score": 0.98,
  "reason": "Corrected OCR misrecognition"
}
```

**Response:**
```json
{
  "success": true
}
```

**Error Response:**
```json
{
  "error": "Failed to update line item",
  "message": "Line item not found"
}
```

## Review API

### POST /api/review/batch
Batch approve or reject multiple documents.

**Request Body:**
```json
{
  "document_ids": ["uuid1", "uuid2", "uuid3"],
  "action": "approve",
  "reason": "Bulk approval for verified documents"
}
```

**Response:**
```json
{
  "success": 2,
  "failed": 1,
  "errors": [
    "Document uuid3: Invalid transition from pending to rejected"
  ]
}
```

### GET /api/review/history/[documentId]
Get audit log for a specific document.

**Response:**
```json
{
  "history": [
    {
      "id": "uuid",
      "document_id": "uuid",
      "line_item_id": null,
      "user_id": "user-uuid",
      "action_type": "document_status_change",
      "old_value": {
        "status": "pending"
      },
      "new_value": {
        "status": "under_review"
      },
      "notes": "Opened for review",
      "created_at": "2024-01-15T10:00:00Z"
    },
    {
      "id": "uuid",
      "document_id": "uuid",
      "line_item_id": "uuid",
      "user_id": "user-uuid",
      "action_type": "ocr_correction",
      "old_value": {
        "item_name": "Portland Cment 50kg"
      },
      "new_value": {
        "item_name": "Portland Cement 50kg"
      },
      "notes": "Fixed OCR typo",
      "created_at": "2024-01-15T10:05:00Z"
    }
  ]
}
```

### GET /api/review/statistics
Get overall review statistics.

**Response:**
```json
{
  "totalDocuments": 100,
  "pending": 30,
  "under_review": 20,
  "approved": 40,
  "rejected": 10
}
```

## State Machine

### Review Workflow States

```
pending → under_review → approved
                       ↘ rejected
```

### State Transitions

| From | To | Action | Description |
|------|----|---------|-------------|
| pending | under_review | open_for_review | User opens document for review |
| under_review | approved | approve_document | User approves document and all line items |
| under_review | rejected | reject_document | User rejects entire document |
| under_review | pending | revert_to_pending | User closes document without action (optional) |
| approved | under_review | reopen_for_review | User reopens approved document for changes |
| rejected | under_review | reopen_for_review | User reopens rejected document for review |

### State Machine Validation

The API will validate state transitions before applying them:

- **Valid Transition:** `pending → under_review` ✅
- **Invalid Transition:** `approved → pending` ❌ (must go through under_review first)

## Audit Log Types

All review actions are automatically logged with the following types:

- `document_status_change`: Document status updated
- `document_deleted`: Document deleted
- `line_item_updated`: Line item modified
- `ocr_correction`: OCR text corrected
- `sku_matched`: SKU manually matched
- `sku_unmatched`: SKU unmatched
- `batch_approve`: Batch approval operation
- `batch_reject`: Batch rejection operation

Each audit log entry includes:
- Document ID and optionally line item ID
- User ID from Supabase auth
- Action type
- Old and new values (JSONB)
- Optional notes/reason
- Timestamp

## Error Handling

All endpoints return consistent error responses:

```json
{
  "error": "Error category",
  "message": "Detailed error message"
}
```

Common HTTP status codes:
- `200 OK`: Successful request
- `400 Bad Request`: Invalid request body or parameters
- `401 Unauthorized`: Missing or invalid authentication
- `404 Not Found`: Resource not found
- `500 Internal Server Error`: Server error

## Rate Limiting

Currently, there is no rate limiting enforced. Consider implementing rate limiting for production use.

## Pagination

Document queue uses cursor-based pagination:

```javascript
// Fetch first page
GET /api/documents?page=1&pageSize=20

// Fetch second page
GET /api/documents?page=2&pageSize=20
```

The response includes `total` count for calculating total pages:
```javascript
const totalPages = Math.ceil(response.total / pageSize);
```

## Real-time Updates

Supabase real-time subscriptions are enabled for:
- `documents` table
- `line_items` table

To subscribe to real-time updates in your frontend:

```javascript
import { supabase } from '@/lib/supabase';

const channel = supabase
  .channel('documents-updates')
  .on(
    'postgres_changes',
    {
      event: '*',
      schema: 'public',
      table: 'documents',
    },
    (payload) => {
      console.log('Document changed:', payload);
      // Refresh your data here
    }
  )
  .subscribe();
```

## Testing Examples

### Example 1: Fetch and approve a document

```javascript
// Fetch document queue
const queue = await fetch('/api/documents?status=pending&page=1&pageSize=10')
  .then(r => r.json());

// Fetch document detail
const detail = await fetch(`/api/documents/${queue.documents[0].id}`)
  .then(r => r.json());

// Update status
await fetch(`/api/documents/${detail.document.id}/status`, {
  method: 'PATCH',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ status: 'approved', reason: 'Verified all items' })
});
```

### Example 2: Batch approve multiple documents

```javascript
const documentIds = ['uuid1', 'uuid2', 'uuid3'];

const result = await fetch('/api/review/batch', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    document_ids: documentIds,
    action: 'approve',
    reason: 'Verified by procurement team'
  })
}).then(r => r.json());

console.log(`Approved: ${result.success}, Failed: ${result.failed}`);
```

### Example 3: Update line item with SKU matching

```javascript
await fetch(`/api/line-items/${lineItemId}`, {
  method: 'PATCH',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({
    sku_id: 'sku-uuid',
    sku_code: 'CMT-001',
    sku_name: 'Portland Cement 50kg',
    match_status: 'manual',
    match_score: 0.98,
    reason: 'Manual SKU match'
  })
});
```

## Integration with Frontend

The Zustand store (`web/lib/store.ts`) is pre-configured to use these API routes. Update the store methods to call the new API endpoints:

```typescript
// Example: Update document status using API
updateDocumentStatus: async (id, status) => {
  await fetch(`/api/documents/${id}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status })
  });
  // Refresh documents
  await get().fetchDocuments();
},
```