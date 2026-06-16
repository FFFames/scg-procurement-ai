import { NextRequest, NextResponse } from 'next/server';
import { getDocumentReviewHistory } from '@/lib/review-service';

/**
 * GET /api/review/history/[documentId] - Get review history for a document
 */
export async function GET(
  request: NextRequest,
  { params }: { params: { documentId: string } }
) {
  try {
    const history = await getDocumentReviewHistory(params.documentId);

    return NextResponse.json({ history });
  } catch (error) {
    console.error('Error fetching review history:', error);
    return NextResponse.json(
      {
        error: 'Failed to fetch review history',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}