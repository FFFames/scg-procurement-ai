/**
 * Review Service
 *
 * Service layer for review workflow operations including:
 * - Document queue management
 * - Review actions and audit logging
 * - OCR corrections
 * - SKU matching
 */

import { supabase } from './supabase';
import { Document, LineItem, DocumentStatus } from './types';
import { getNextState, canTransition } from './state-machine';

export interface ReviewActionInput {
  document_id: string;
  line_item_id?: string;
  action_type: ReviewActionType;
  old_value?: Record<string, unknown>;
  new_value?: Record<string, unknown>;
  notes?: string;
}

export type ReviewActionType =
  | 'document_status_change'
  | 'document_deleted'
  | 'line_item_updated'
  | 'ocr_correction'
  | 'sku_matched'
  | 'sku_unmatched'
  | 'batch_approve'
  | 'batch_reject';

export interface DocumentQueueFilters {
  status?: DocumentStatus | 'all';
  page?: number;
  pageSize?: number;
  search?: string;
  dateFrom?: string;
  dateTo?: string;
}

export interface BatchActionInput {
  document_ids: string[];
  action: 'approve' | 'reject';
  reason?: string;
}

/**
 * Fetch document queue with pagination and filters
 */
export async function fetchDocumentQueue(
  filters: DocumentQueueFilters = {}
): Promise<{ documents: Document[]; total: number }> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  const {
    status = 'pending',
    page = 1,
    pageSize = 20,
    search,
    dateFrom,
    dateTo,
  } = filters;

  let query = supabase
    .from('documents')
    .select('*', { count: 'exact' })
    .order('created_at', { ascending: false });

  if (status !== 'all') {
    query = query.eq('status', status);
  }

  if (search) {
    query = query.or(`vendor_name.ilike.%${search}%,document_type.ilike.%${search}%`);
  }

  if (dateFrom) {
    query = query.gte('document_date', dateFrom);
  }

  if (dateTo) {
    query = query.lte('document_date', dateTo);
  }

  const from = (page - 1) * pageSize;
  const to = from + pageSize - 1;

  const { data, error, count } = await query.range(from, to);

  if (error) {
    throw new Error(`Failed to fetch documents: ${error.message}`);
  }

  return {
    documents: data || [],
    total: count || 0,
  };
}

/**
 * Fetch document detail with line items
 */
export async function fetchDocumentDetail(
  documentId: string
): Promise<{ document: Document; lineItems: LineItem[] }> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  // Fetch document
  const { data: document, error: docError } = await supabase
    .from('documents')
    .select('*')
    .eq('id', documentId)
    .single();

  if (docError) {
    throw new Error(`Failed to fetch document: ${docError.message}`);
  }

  // Fetch line items
  const { data: lineItems, error: itemsError } = await supabase
    .from('line_items')
    .select('*')
    .eq('document_id', documentId)
    .order('line_number', { ascending: true });

  if (itemsError) {
    throw new Error(`Failed to fetch line items: ${itemsError.message}`);
  }

  return {
    document,
    lineItems: lineItems || [],
  };
}

/**
 * Log review action to audit log
 */
export async function logReviewAction(input: ReviewActionInput): Promise<void> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  const { error } = await supabase.from('review_actions').insert({
    document_id: input.document_id,
    line_item_id: input.line_item_id || null,
    user_id: await getCurrentUserId(),
    action_type: input.action_type,
    old_value: input.old_value || null,
    new_value: input.new_value || null,
    notes: input.notes || null,
  });

  if (error) {
    throw new Error(`Failed to log review action: ${error.message}`);
  }
}

/**
 * Update document status with state machine validation
 */
export async function updateDocumentStatus(
  documentId: string,
  newStatus: DocumentStatus,
  reason?: string
): Promise<void> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  // Fetch current document
  const { data: document, error: fetchError } = await supabase
    .from('documents')
    .select('status')
    .eq('id', documentId)
    .single();

  if (fetchError) {
    throw new Error(`Failed to fetch document: ${fetchError.message}`);
  }

  const currentStatus = document.status as DocumentStatus;

  // Validate state transition
  if (!canTransition(currentStatus, newStatus)) {
    throw new Error(
      `Invalid transition from ${currentStatus} to ${newStatus}`
    );
  }

  // Update document status
  const { error: updateError } = await supabase
    .from('documents')
    .update({
      status: newStatus,
      updated_at: new Date().toISOString(),
    })
    .eq('id', documentId);

  if (updateError) {
    throw new Error(`Failed to update document: ${updateError.message}`);
  }

  // Log review action
  await logReviewAction({
    document_id: documentId,
    action_type: 'document_status_change',
    old_value: { status: currentStatus },
    new_value: { status: newStatus },
    notes: reason,
  });
}

/**
 * Update line item with OCR correction or SKU matching
 */
export async function updateLineItem(
  lineItemId: string,
  updates: Partial<LineItem>,
  reason?: string
): Promise<void> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  // Fetch current line item
  const { data: lineItem, error: fetchError } = await supabase
    .from('line_items')
    .select('*')
    .eq('id', lineItemId)
    .single();

  if (fetchError) {
    throw new Error(`Failed to fetch line item: ${fetchError.message}`);
  }

  const oldValues: Partial<LineItem> = {};
  if (updates.item_name && updates.item_name !== lineItem.item_name) {
    oldValues.item_name = lineItem.item_name;
  }
  if (updates.quantity && updates.quantity !== lineItem.quantity) {
    oldValues.quantity = lineItem.quantity;
  }
  if (updates.unit && updates.unit !== lineItem.unit) {
    oldValues.unit = lineItem.unit;
  }
  if (updates.sku_id && updates.sku_id !== lineItem.sku_id) {
    oldValues.sku_id = lineItem.sku_id;
  }

  // Update line item
  const { error: updateError } = await supabase
    .from('line_items')
    .update({
      ...updates,
      updated_at: new Date().toISOString(),
    })
    .eq('id', lineItemId);

  if (updateError) {
    throw new Error(`Failed to update line item: ${updateError.message}`);
  }

  // Log review action
  const actionType: ReviewActionType = updates.sku_id
    ? 'sku_matched'
    : 'ocr_correction';

  await logReviewAction({
    document_id: lineItem.document_id,
    line_item_id: lineItemId,
    action_type,
    old_value: oldValues as Record<string, unknown>,
    new_value: updates as Record<string, unknown>,
    notes: reason,
  });
}

/**
 * Batch approve or reject documents
 */
export async function batchDocumentAction(
  input: BatchActionInput
): Promise<{ success: number; failed: number; errors: string[] }> {
  const { document_ids, action, reason } = input;

  const results = {
    success: 0,
    failed: 0,
    errors: [] as string[],
  };

  for (const documentId of document_ids) {
    try {
      const targetStatus = action === 'approve' ? 'approved' : 'rejected';
      await updateDocumentStatus(documentId, targetStatus, reason);

      await logReviewAction({
        document_id: documentId,
        action_type: action === 'approve' ? 'batch_approve' : 'batch_reject',
        new_value: { status: targetStatus },
        notes: reason,
      });

      results.success++;
    } catch (error) {
      results.failed++;
      results.errors.push(
        `Document ${documentId}: ${error instanceof Error ? error.message : 'Unknown error'}`
      );
    }
  }

  return results;
}

/**
 * Get review actions for a document
 */
export async function getDocumentReviewHistory(
  documentId: string
): Promise<ReviewActionInput[]> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  const { data, error } = await supabase
    .from('review_actions')
    .select('*')
    .eq('document_id', documentId)
    .order('created_at', { ascending: true });

  if (error) {
    throw new Error(`Failed to fetch review history: ${error.message}`);
  }

  return data || [];
}

/**
 * Get review statistics
 */
export async function getReviewStatistics(): Promise<{
  totalDocuments: number;
  pending: number;
  under_review: number;
  approved: number;
  rejected: number;
}> {
  if (!supabase) {
    throw new Error('Supabase not configured');
  }

  const { data, error } = await supabase
    .from('documents')
    .select('status');

  if (error) {
    throw new Error(`Failed to fetch statistics: ${error.message}`);
  }

  const stats = {
    totalDocuments: data?.length || 0,
    pending: 0,
    under_review: 0,
    approved: 0,
    rejected: 0,
  };

  data?.forEach((doc) => {
    const status = doc.status as DocumentStatus;
    if (status in stats) {
      stats[status]++;
    }
  });

  return stats;
}

/**
 * Get current user ID from Supabase auth
 */
async function getCurrentUserId(): Promise<string> {
  if (!supabase) {
    return 'anonymous';
  }

  const { data: { user } } = await supabase.auth.getUser();
  return user?.id || 'anonymous';
}