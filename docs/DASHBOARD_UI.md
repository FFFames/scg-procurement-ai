# SCG Procurement AI - HITL Dashboard UI

Next.js 15 + Tailwind CSS 3.4 + Zustand + Supabase Real-time Dashboard สำหรับ review/correct OCR results และ approve/reject SKU matches.

## เกณฑ์สำเร็จ (Phase 5.1)

### ✅ ฟีเจอร์ครบถ้วน
- All pages render
- CRUD operations work (documents + line items)
- Realtime updates via Supabase
- Responsive design (mobile-first + overlay view)

## โครงสร้างไฟล์

```
web/
├── app/
│   ├── layout.tsx              # Root layout with globals.css
│   ├── page.tsx                # Main dashboard (ErrorBoundary + Toast + Mobile view)
│   ├── globals.css             # Tailwind + custom CSS variables
│   └── MobileDocumentView.tsx  # Mobile overlay for document details
├── components/
│   ├── DocumentQueue.tsx       # Left sidebar: document list + pagination
│   ├── DocumentView.tsx        # Right panel: document details + actions
│   ├── DocumentDetail.tsx      # Document metadata + line items summary
│   ├── LineItemsTable.tsx      # Read-only table of line items
│   ├── LineItemEditor.tsx      # Edit line items + manual SKU matching
│   ├── FilterBar.tsx           # Search + status + date range filters
│   ├── Pagination.tsx          # Pagination controls
│   ├── Toast.tsx               # Toast notifications (error/success/info)
│   ├── ErrorBoundary.tsx       # Error boundary wrapper
│   └── LoadingSpinner.tsx      # Loading indicator
├── lib/
│   ├── store.ts                # Zustand store + Supabase integration
│   ├── supabase.ts             # Supabase client
│   ├── types.ts                # TypeScript types
│   ├── utils.ts                # Utility functions (cn, formatDate, formatCurrency, etc.)
│   └── useDebounce.ts          # Debounce hook (500ms)
└── package.json                # Dependencies
```

## ฟีเจอร์หลัก

### 1. Document Queue
- แสดงรายการ documents พร้อม metadata (type, vendor, date, total, OCR confidence)
- Status badges (pending/reviewing/approved/rejected)
- Select document เพื่อดูรายละเอียด
- Pagination (configurable page size)

### 2. Filtering & Search
- **Debounced search (500ms):** ค้นหาตาม vendor name หรือ document type
- **Status filter:** pending, reviewing, approved, rejected, all
- **Date range filter:** เลือกวันที่เริ่มและสิ้นสุด
- Apply/Clear buttons สำหรับ date filters

### 3. Document View
- Document metadata (type, vendor, date, total, OCR confidence)
- Document image preview (ถ้ามี)
- Toggle between detail view และ line items table
- Approve/Reject/Delete actions

### 4. Line Items
- Read-only table แสดง:
  - Line number
  - Item name
  - Matched SKU (code + name)
  - Quantity + unit
  - Match status (auto/manual/none)
  - OCR confidence score

### 5. Line Item Editor
- Edit item name, quantity, unit
- Manual SKU matching:
  - Search SKUs by code or name
  - Dropdown with search results
  - Auto-update match_status to 'manual'
- Save/Cancel buttons

### 6. Real-time Updates
- Supabase realtime subscription
- Auto-refresh เมื่อมี changes ใน database
- Toast notifications สำหรับ errors

### 7. Responsive Design
- **Desktop:** 2-column layout (queue + view)
- **Mobile:** Single-column queue พร้อม overlay view สำหรับ document details
- Back button สำหรับ return to queue
- Responsive spacing และ typography

### 8. Error Handling
- ErrorBoundary component สำหรับ catch React errors
- Toast notifications สำหรับ display errors
- Graceful fallback UIs

## CRUD Operations

### Documents
- **Create:** (ผ่าน backend/OCR pipeline)
- **Read:** fetchDocuments (with filters + pagination)
- **Update:** updateDocumentStatus (approve/reject)
- **Delete:** deleteDocument (with confirmation)

### Line Items
- **Create:** (ผ่าน backend/OCR pipeline)
- **Read:** fetchLineItems (on document selection)
- **Update:** updateLineItem (manual editing + SKU matching)
- **Delete:** (ผ่าน backend)

## Supabase Schema

### Tables
```sql
-- documents
CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_type TEXT NOT NULL,
  vendor_name TEXT NOT NULL,
  document_date DATE NOT NULL,
  total_amount DECIMAL NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending', 'reviewing', 'approved', 'rejected')),
  ocr_confidence DECIMAL NOT NULL CHECK (ocr_confidence >= 0 AND ocr_confidence <= 1),
  image_url TEXT,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- line_items
CREATE TABLE line_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  line_number INTEGER NOT NULL,
  item_name TEXT NOT NULL,
  quantity DECIMAL NOT NULL,
  unit TEXT NOT NULL,
  ocr_confidence DECIMAL NOT NULL CHECK (ocr_confidence >= 0 AND ocr_confidence <= 1),
  sku_id UUID REFERENCES skus(id),
  sku_code TEXT,
  sku_name TEXT,
  match_status TEXT NOT NULL CHECK (match_status IN ('auto', 'manual', 'none')),
  match_score DECIMAL,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- skus
CREATE TABLE skus (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  -- ... additional SKU fields
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);
```

## Environment Variables

```bash
# .env.local
NEXT_PUBLIC_SUPABASE_URL=your_supabase_url
NEXT_PUBLIC_SUPABASE_ANON_KEY=your_supabase_anon_key
```

## Scripts

```bash
npm run dev          # Start development server
npm run build        # Build for production
npm run start        # Start production server
npm run lint         # Run ESLint
npm run format       # Format code with Prettier
npm run format:check # Check formatting
```

## Dependencies

- **next:** ^15.0.3
- **react:** ^19.0.0
- **@supabase/supabase-js:** ^2.45.0
- **zustand:** ^5.0.0
- **lucide-react:** ^0.454.0
- **clsx:** ^2.1.1
- **tailwind-merge:** ^2.5.4

## Thai Localization

- UI labels in English
- Date formatting in Thai locale (th-TH)
- Currency in THB (฿)

## Performance Optimizations

- Debounced search (500ms)
- Pagination (configurable page size)
- Lazy loading of line items (on document selection)
- Supabase realtime with eventsPerSecond limit

## Accessibility

- Semantic HTML
- ARIA labels สำหรับ screen readers
- Keyboard navigation support
- Focus management
- Color contrast compliance

## Build Status

✅ Production build successful
✅ All pages generated as static content
✅ TypeScript compilation passed
✅ ESLint warnings only (no errors)

## Known Limitations

- Image preview uses basic `<img>` tag (could upgrade to next/image for optimization)
- Toast notifications not persistent (auto-dismiss after 3 seconds)
- Mobile view is overlay-based (could implement separate route)

## Next Steps (Phase 5.2)

- Implement SKU matching AI suggestions
- Add bulk actions (approve multiple documents)
- Implement advanced analytics dashboard
- Add export functionality (CSV/Excel)
- Implement user authentication/authorization
- Add audit logging
- Implement document versioning