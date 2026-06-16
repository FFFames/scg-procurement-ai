import { NextRequest, NextResponse } from 'next/server';
import { updateDocumentStatus } from '@/lib/review-service';

/**
 * PATCH /api/documents/[id]/status - Update document status
 *
 * Body: { status: 'pending' | 'under_review' | 'approved' | 'rejected', reason?: string }
 */
export async function PATCH(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  try {
    const body = await request.json();
    const { status, reason } = body;

    if (!status) {
      return NextResponse.json(
        { error: 'Status is required' },
        { status: 400 }
      );
    }

    await updateDocumentStatus(params.id, status, reason);

    return NextResponse.json({ success: true });
  } catch (error) {
    console.error('Error updating document status:', error);
    return NextResponse.json(
      {
        error: 'Failed to update document status',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}