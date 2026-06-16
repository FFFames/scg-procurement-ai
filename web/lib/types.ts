export type DocumentStatus = 'pending' | 'reviewing' | 'approved' | 'rejected';
export type MatchStatus = 'auto' | 'manual' | 'none';

export interface LineItem {
  id: string;
  document_id: string;
  line_number: number;
  item_name: string;
  quantity: number;
  unit: string;
  ocr_confidence: number;
  sku_id: string | null;
  sku_code: string | null;
  sku_name: string | null;
  match_status: MatchStatus;
  match_score: number | null;
  created_at: string;
  updated_at: string;
}

export interface Document {
  id: string;
  document_type: string;
  vendor_name: string;
  document_date: string;
  total_amount: number;
  status: DocumentStatus;
  ocr_confidence: number;
  image_url: string | null;
  created_at: string;
  updated_at: string;
  line_items?: LineItem[];
}

export interface FilterOptions {
  status: DocumentStatus | 'all';
  dateFrom?: string;
  dateTo?: string;
  vendor?: string;
  search: string;
}

export interface Pagination {
  page: number;
  pageSize: number;
  total: number;
}