import { create } from 'zustand';
import { Document, FilterOptions, Pagination, LineItem } from './types';
import { supabase } from './supabase';

interface DashboardState {
  documents: Document[];
  selectedDocument: Document | null;
  filters: FilterOptions;
  pagination: Pagination;
  loading: boolean;
  error: string | null;
  availableSKUs: Array<{ id: string; code: string; name: string }>;

  // Actions
  setDocuments: (documents: Document[]) => void;
  setSelectedDocument: (document: Document | null) => void;
  setFilters: (filters: Partial<FilterOptions>) => void;
  setPagination: (pagination: Partial<Pagination>) => void;
  setLoading: (loading: boolean) => void;
  setError: (error: string | null) => void;
  fetchDocuments: () => Promise<void>;
  updateDocumentStatus: (id: string, status: Document['status']) => Promise<void>;
  deleteDocument: (id: string) => Promise<void>;
  fetchLineItems: (documentId: string) => Promise<void>;
  updateLineItem: (itemId: string, updates: Partial<LineItem>) => Promise<void>;
  fetchAvailableSKUs: () => Promise<void>;
  subscribeToUpdates: () => () => void;
}

const initialFilters: FilterOptions = {
  status: 'pending',
  search: '',
};

const initialPagination: Pagination = {
  page: 1,
  pageSize: 20,
  total: 0,
};

export const useDashboardStore = create<DashboardState>((set, get) => ({
  documents: [],
  selectedDocument: null,
  filters: initialFilters,
  pagination: initialPagination,
  loading: false,
  error: null,
  availableSKUs: [],

  setDocuments: (documents) => set({ documents }),
  setSelectedDocument: (document) => set({ selectedDocument: document }),
  setFilters: (newFilters) => set((state) => ({ filters: { ...state.filters, ...newFilters } })),
  setPagination: (newPagination) => set((state) => ({ pagination: { ...state.pagination, ...newPagination } })),
  setLoading: (loading) => set({ loading }),
  setError: (error) => set({ error }),

  fetchDocuments: async () => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    set({ loading: true, error: null });
    try {
      const { filters, pagination } = get();

      let query = supabase
        .from('documents')
        .select('*', { count: 'exact' })
        .order('created_at', { ascending: false });

      if (filters.status !== 'all') {
        query = query.eq('status', filters.status);
      }

      if (filters.search) {
        query = query.or(`vendor_name.ilike.%${filters.search}%,document_type.ilike.%${filters.search}%`);
      }

      if (filters.dateFrom) {
        query = query.gte('document_date', filters.dateFrom);
      }

      if (filters.dateTo) {
        query = query.lte('document_date', filters.dateTo);
      }

      const from = (pagination.page - 1) * pagination.pageSize;
      const to = from + pagination.pageSize - 1;

      const { data, error, count } = await query.range(from, to);

      if (error) throw error;

      set({
        documents: data || [],
        pagination: { ...pagination, total: count || 0 },
        loading: false,
      });
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to fetch documents',
        loading: false,
      });
    }
  },

  updateDocumentStatus: async (id, status) => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    try {
      const { error } = await supabase
        .from('documents')
        .update({ status, updated_at: new Date().toISOString() })
        .eq('id', id);

      if (error) throw error;

      set((state) => ({
        documents: state.documents.map((doc) =>
          doc.id === id ? { ...doc, status, updated_at: new Date().toISOString() } : doc
        ),
      }));
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to update document',
      });
    }
  },

  deleteDocument: async (id) => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    try {
      const { error } = await supabase.from('documents').delete().eq('id', id);

      if (error) throw error;

      set((state) => ({
        documents: state.documents.filter((doc) => doc.id !== id),
        selectedDocument: state.selectedDocument?.id === id ? null : state.selectedDocument,
      }));
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to delete document',
      });
    }
  },

  fetchLineItems: async (documentId) => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    try {
      const { data, error } = await supabase
        .from('line_items')
        .select('*')
        .eq('document_id', documentId)
        .order('line_number', { ascending: true });

      if (error) throw error;

      set((state) => ({
        selectedDocument: state.selectedDocument?.id === documentId
          ? { ...state.selectedDocument, line_items: data || [] }
          : state.selectedDocument,
      }));
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to fetch line items',
      });
    }
  },

  updateLineItem: async (itemId, updates) => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    try {
      const { error } = await supabase
        .from('line_items')
        .update({ ...updates, updated_at: new Date().toISOString() })
        .eq('id', itemId);

      if (error) throw error;

      set((state) => ({
        selectedDocument: state.selectedDocument
          ? {
              ...state.selectedDocument,
              line_items: state.selectedDocument.line_items?.map((item) =>
                item.id === itemId ? { ...item, ...updates } : item
              ) || [],
            }
          : null,
      }));
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to update line item',
      });
    }
  },

  fetchAvailableSKUs: async () => {
    if (!supabase) {
      set({ error: 'Supabase not configured' });
      return;
    }

    try {
      const { data, error } = await supabase
        .from('skus')
        .select('id, code, name')
        .order('code', { ascending: true });

      if (error) throw error;

      set({ availableSKUs: data || [] });
    } catch (error) {
      set({
        error: error instanceof Error ? error.message : 'Failed to fetch SKUs',
      });
    }
  },

  subscribeToUpdates: () => {
    if (!supabase) {
      return () => {};
    }

    const channel = supabase
      .channel('documents-updates')
      .on(
        'postgres_changes',
        {
          event: '*',
          schema: 'public',
          table: 'documents',
        },
        () => {
          get().fetchDocuments();
        }
      )
      .subscribe();

    return () => {
      if (supabase) {
        supabase.removeChannel(channel);
      }
    };
  },
}));