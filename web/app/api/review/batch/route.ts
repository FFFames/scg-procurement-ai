import { NextRequest, NextResponse } from 'next/server';
import { batchDocumentAction } from '@/lib/review-service';

/**
 * POST /api/review/batch - Batch approve or reject documents
 *
 * Body: {
 *   document_ids: string[],
 *   action: 'approve' | 'reject',
 *   reason?: string
 * }
 */
export async function POST(request: NextRequest) {
  try {
    const body = await request.json();
    const { document_ids, action, reason } = body;

    if (!Array.isArray(document_ids) || document_ids.length === 0) {
      return NextResponse.json(
        { error: 'document_ids array is required' },
        { status: 400 }
      );
    }

    if (!action || !['approve', 'reject'].includes(action)) {
      return NextResponse.json(
        { error: 'action must be either "approve" or "reject"' },
        { status: 400 }
      );
    }

    const result = await batchDocumentAction({ document_ids, action, reason });

    return NextResponse.json(result);
  } catch (error) {
    console.error('Error performing batch action:', error);
    return NextResponse.json(
      {
        error: 'Failed to perform batch action',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}