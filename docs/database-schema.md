# Database Schema Setup

This document describes the database schema required for the SCG Procurement AI HITL Dashboard.

## Tables

### documents

Stores procurement documents (invoices, purchase orders, receipts).

```sql
CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_type TEXT NOT NULL CHECK (document_type IN ('invoice', 'purchase_order', 'receipt')),
  vendor_name TEXT NOT NULL,
  document_date DATE NOT NULL,
  total_amount DECIMAL(10, 2) NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'reviewing', 'approved', 'rejected')),
  ocr_confidence DECIMAL(3, 2) NOT NULL CHECK (ocr_confidence BETWEEN 0 AND 1),
  image_url TEXT,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for common queries
CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_created_at ON documents(created_at DESC);
CREATE INDEX idx_documents_vendor_name ON documents USING gin(vendor_name gin_trgm_ops);

-- Full-text search
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX idx_documents_search ON documents USING gin(
  document_type gin_trgm_ops,
  vendor_name gin_trgm_ops
);

-- Enable realtime for documents table
ALTER PUBLICATION supabase_realtime ADD TABLE documents;
```

### line_items

Stores individual line items from documents with SKU matching information.

```sql
CREATE TABLE line_items (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  line_number INTEGER NOT NULL,
  item_name TEXT NOT NULL,
  quantity DECIMAL(10, 2) NOT NULL,
  unit TEXT NOT NULL,
  ocr_confidence DECIMAL(3, 2) NOT NULL CHECK (ocr_confidence BETWEEN 0 AND 1),
  sku_id UUID REFERENCES skus(id) ON DELETE SET NULL,
  sku_code TEXT,
  sku_name TEXT,
  match_status TEXT NOT NULL DEFAULT 'none' CHECK (match_status IN ('auto', 'manual', 'none')),
  match_score DECIMAL(3, 2) CHECK (match_score BETWEEN 0 AND 1),
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes
CREATE INDEX idx_line_items_document_id ON line_items(document_id);
CREATE INDEX idx_line_items_sku_id ON line_items(sku_id);
CREATE INDEX idx_line_items_match_status ON line_items(match_status);

-- Full-text search on item names
CREATE INDEX idx_line_items_item_name ON line_items USING gin(item_name gin_trgm_ops);
```

### skus

SKU catalog reference table.

```sql
CREATE TABLE skus (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  sku_code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  category TEXT,
  unit TEXT,
  price DECIMAL(10, 2),
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

CREATE INDEX idx_skus_code ON skus(sku_code);
CREATE INDEX idx_skus_name ON skus USING gin(name gin_trgm_ops);
```

## Sample Data

### Sample Documents

```sql
INSERT INTO documents (document_type, vendor_name, document_date, total_amount, status, ocr_confidence) VALUES
('invoice', 'Thai Cement Company', '2024-01-15', 45000.00, 'pending', 0.92),
('invoice', 'SCG Steel Trading', '2024-01-16', 125000.00, 'pending', 0.88),
('purchase_order', 'Construction Materials Ltd', '2024-01-17', 78000.00, 'reviewing', 0.85),
('invoice', 'Home Depot Thailand', '2024-01-18', 32000.00, 'approved', 0.95),
('receipt', 'Hardware Supply Co', '2024-01-19', 8500.00, 'rejected', 0.75);
```

### Sample Line Items

```sql
-- Get a document ID first
WITH doc AS (
  SELECT id FROM documents WHERE vendor_name = 'Thai Cement Company' LIMIT 1
)
INSERT INTO line_items (document_id, line_number, item_name, quantity, unit, ocr_confidence, match_status, match_score)
SELECT
  doc.id,
  unnest(ARRAY[1, 2, 3]) as line_number,
  unnest(ARRAY['Portland Cement 50kg', 'Concrete Mixer 5L', 'Steel Rod 12mm']) as item_name,
  unnest(ARRAY[100.0, 50.0, 200.0]) as quantity,
  unnest(ARRAY['bag', 'liter', 'meter']) as unit,
  unnest(ARRAY[0.95, 0.92, 0.88]) as ocr_confidence,
  unnest(ARRAY['auto', 'auto', 'manual']::text[]) as match_status,
  unnest(ARRAY[0.94, 0.91, 0.85]) as match_score
FROM doc;
```

### Sample SKUs

```sql
INSERT INTO skus (sku_code, name, category, unit, price) VALUES
('CMT-001', 'Portland Cement 50kg', 'Construction', 'bag', 120.00),
('CMT-002', 'White Cement 50kg', 'Construction', 'bag', 150.00),
('TL-001', 'Concrete Mixer 5L', 'Tools', 'liter', 85.00),
('STL-001', 'Steel Rod 12mm', 'Steel', 'meter', 180.00),
('STL-002', 'Steel Rod 16mm', 'Steel', 'meter', 250.00);
```

## Row Level Security (RLS)

Enable RLS for security:

```sql
-- Enable RLS
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE line_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE skus ENABLE ROW LEVEL SECURITY;

-- Policies for authenticated users
CREATE POLICY "Users can view all documents" ON documents
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can update document status" ON documents
  FOR UPDATE TO authenticated USING (true)
  WITH CHECK (auth.uid() IS NOT NULL);

CREATE POLICY "Users can view all line items" ON line_items
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can update line items" ON line_items
  FOR UPDATE TO authenticated USING (true)
  WITH CHECK (auth.uid() IS NOT NULL);

CREATE POLICY "Users can view all SKUs" ON skus
  FOR SELECT TO authenticated USING (true);
```

## Functions

### Updated At Trigger

Automatically update `updated_at` timestamp:

```sql
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_line_items_updated_at BEFORE UPDATE ON line_items
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_skus_updated_at BEFORE UPDATE ON skus
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
```

## Migration Order

1. Create tables (documents, line_items, skus)
2. Create indexes
3. Create functions and triggers
4. Insert sample data
5. Enable RLS and policies
6. Enable realtime