-- Initial schema for SCG Procurement AI

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

-- SKUs table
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

-- Documents table
CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_type TEXT NOT NULL CHECK (document_type IN ('invoice', 'purchase_order', 'receipt')),
  vendor_name TEXT NOT NULL,
  document_date DATE NOT NULL,
  total_amount DECIMAL(10, 2) NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'under_review', 'approved', 'rejected')),
  ocr_confidence DECIMAL(3, 2) NOT NULL CHECK (ocr_confidence BETWEEN 0 AND 1),
  image_url TEXT,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
  updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Line items table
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

-- Review actions table (audit log)
CREATE TABLE review_actions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  line_item_id UUID REFERENCES line_items(id) ON DELETE SET NULL,
  user_id TEXT NOT NULL,
  action_type TEXT NOT NULL CHECK (action_type IN (
    'document_status_change',
    'document_deleted',
    'line_item_updated',
    'ocr_correction',
    'sku_matched',
    'sku_unmatched'
  )),
  old_value JSONB,
  new_value JSONB,
  notes TEXT,
  created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- Indexes for documents
CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_created_at ON documents(created_at DESC);
CREATE INDEX idx_documents_vendor_name ON documents USING gin(vendor_name gin_trgm_ops);
CREATE INDEX idx_documents_document_type ON documents USING gin(document_type gin_trgm_ops);
CREATE INDEX idx_documents_search ON documents USING gin(
  document_type gin_trgm_ops,
  vendor_name gin_trgm_ops
);

-- Indexes for line items
CREATE INDEX idx_line_items_document_id ON line_items(document_id);
CREATE INDEX idx_line_items_sku_id ON line_items(sku_id);
CREATE INDEX idx_line_items_match_status ON line_items(match_status);
CREATE INDEX idx_line_items_item_name ON line_items USING gin(item_name gin_trgm_ops);

-- Indexes for SKUs
CREATE INDEX idx_skus_code ON skus(sku_code);
CREATE INDEX idx_skus_name ON skus USING gin(name gin_trgm_ops);

-- Indexes for review actions
CREATE INDEX idx_review_actions_document_id ON review_actions(document_id);
CREATE INDEX idx_review_actions_user_id ON review_actions(user_id);
CREATE INDEX idx_review_actions_created_at ON review_actions(created_at DESC);

-- Function to update updated_at column
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
  NEW.updated_at = NOW();
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Triggers for updated_at
CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_line_items_updated_at BEFORE UPDATE ON line_items
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

CREATE TRIGGER update_skus_updated_at BEFORE UPDATE ON skus
  FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Enable Row Level Security
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE line_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE skus ENABLE ROW LEVEL SECURITY;
ALTER TABLE review_actions ENABLE ROW LEVEL SECURITY;

-- RLS Policies
CREATE POLICY "Users can view all documents" ON documents
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can update documents" ON documents
  FOR UPDATE TO authenticated USING (auth.uid() IS NOT NULL)
  WITH CHECK (auth.uid() IS NOT NULL);

CREATE POLICY "Users can delete documents" ON documents
  FOR DELETE TO authenticated USING (auth.uid() IS NOT NULL);

CREATE POLICY "Users can view all line items" ON line_items
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can update line items" ON line_items
  FOR UPDATE TO authenticated USING (auth.uid() IS NOT NULL)
  WITH CHECK (auth.uid() IS NOT NULL);

CREATE POLICY "Users can view all SKUs" ON skus
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can view review actions" ON review_actions
  FOR SELECT TO authenticated USING (true);

CREATE POLICY "Users can insert review actions" ON review_actions
  FOR INSERT TO authenticated WITH CHECK (auth.uid() IS NOT NULL);

-- Enable realtime
ALTER PUBLICATION supabase_realtime ADD TABLE documents;
ALTER PUBLICATION supabase_realtime ADD TABLE line_items;