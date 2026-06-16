import { NextRequest, NextResponse } from 'next/server';
import { logReviewAction } from '@/lib/review-service';

/**
 * POST /api/review/actions - Log a review action (audit log)
 *
 * Body: {
 *   document_id: string;
 *   line_item_id?: string;
 *   action_type: 'document_status_change' | 'document_deleted' | 'line_item_updated' |
 *               'ocr_correction' | 'sku_matched' | 'sku_unmatched' | 'batch_approve' | 'batch_reject';
 *   old_value?: Record<string, unknown>;
 *   new_value?: Record<string, unknown>;
 *   notes?: string;
 * }
 */
export async function POST(request: NextRequest) {
  try {
    const body = await request.json();

    const {
      document_id,
      line_item_id,
      action_type,
      old_value,
      new_value,
      notes,
    } = body;

    if (!document_id || !action_type) {
      return NextResponse.json(
        { error: 'document_id and action_type are required' },
        { status: 400 }
      );
    }

    await logReviewAction({
      document_id,
      line_item_id,
      action_type,
      old_value,
      new_value,
      notes,
    });

    return NextResponse.json({ success: true });
  } catch (error) {
    console.error('Error logging review action:', error);
    return NextResponse.json(
      {
        error: 'Failed to log review action',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}