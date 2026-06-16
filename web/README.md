# SCG Procurement AI - HITL Dashboard

Human-in-the-loop dashboard for reviewing OCR results and approving SKU matches.

## Tech Stack

- **Next.js 15+** - React framework with App Router
- **React 19** - UI library
- **TypeScript** - Type safety
- **Tailwind CSS 3.4+** - Utility-first CSS
- **Zustand** - State management
- **Supabase** - Backend & Realtime updates
- **Lucide React** - Icons

## Setup

1. Install dependencies:
```bash
cd web
npm install
```

2. Configure environment variables:
```bash
cp .env.example .env.local
```

Edit `.env.local` with your Supabase credentials:
```
NEXT_PUBLIC_SUPABASE_URL=your-supabase-project-url
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-anon-key
```

3. Run development server:
```bash
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

## Project Structure

```
web/
├── app/
│   ├── layout.tsx          # Root layout with metadata
│   ├── page.tsx            # Main dashboard page
│   └── globals.css         # Global styles & Tailwind
├── components/
│   ├── DocumentQueue.tsx   # Left sidebar document list
│   ├── DocumentView.tsx    # Right panel document detail
│   ├── LineItemsTable.tsx  # Line items review table
│   ├── DocumentDetail.tsx  # Document metadata view
│   └── FilterBar.tsx       # Search & filter controls
├── lib/
│   ├── supabase.ts         # Supabase client setup
│   ├── store.ts            # Zustand state store
│   ├── types.ts            # TypeScript interfaces
│   └── utils.ts            # Utility functions
└── public/                 # Static assets
```

## Features

### Document Queue (Left Sidebar)
- List of documents awaiting review
- Status badges (pending, reviewing, approved, rejected)
- Vendor name, document type, date, amount
- OCR confidence indicator
- Click to select document

### Document View (Right Panel)
- Document header with metadata
- Toggle between line items and details view
- Line items table with SKU matches
- Approve/Reject actions
- Real-time updates via Supabase

### Filters & Search
- Filter by document status
- Search by vendor name or document type
- Real-time filtering

### State Management (Zustand)
- Documents list with pagination
- Selected document state
- Filter options
- Loading and error states
- Realtime subscription to updates

## Database Schema

The dashboard expects Supabase tables:

### `documents`
```sql
CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_type TEXT NOT NULL,
  vendor_name TEXT NOT NULL,
  document_date DATE NOT NULL,
  total_amount DECIMAL NOT NULL,
  status TEXT CHECK (status IN ('pending', 'reviewing', 'approved', 'rejected')),
  ocr_confidence DECIMAL NOT NULL,
  image_url TEXT,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_created_at ON documents(created_at DESC);
```

### `line_items`
```sql
CREATE TABLE line_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
  line_number INTEGER NOT NULL,
  item_name TEXT NOT NULL,
  quantity DECIMAL NOT NULL,
  unit TEXT NOT NULL,
  ocr_confidence DECIMAL NOT NULL,
  sku_id UUID,
  sku_code TEXT,
  sku_name TEXT,
  match_status TEXT CHECK (match_status IN ('auto', 'manual', 'none')),
  match_score DECIMAL,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_line_items_document_id ON line_items(document_id);
```

Enable realtime:
```sql
ALTER PUBLICATION supabase_realtime ADD TABLE documents;
```

## Development

### Available Scripts

- `npm run dev` - Start development server
- `npm run build` - Build for production
- `npm run start` - Start production server
- `npm run lint` - Run ESLint
- `npm run format` - Format code with Prettier
- `npm run format:check` - Check formatting

### Adding New Features

1. Create component in `components/`
2. Add types to `lib/types.ts`
3. Update store in `lib/store.ts` if needed
4. Import and use in `app/page.tsx`

## Production Deployment

```bash
npm run build
npm run start
```

Environment variables must be set in production.

## Responsive Design

The dashboard is mobile-first but optimized for desktop use:
- Sidebar collapses on mobile
- Tables scroll horizontally on small screens
- Touch-friendly buttons

## Accessibility

- Semantic HTML
- ARIA labels where needed
- Keyboard navigation support
- High contrast text for confidence indicators

## Performance

- Next.js 15 with React Server Components
- Optimistic UI updates
- Debounced search input
- Lazy loading images
- Tailwind CSS purging in production

## License

Internal use for SCG Procurement AI project.