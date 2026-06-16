import { NextRequest, NextResponse } from 'next/server';
import { fetchDocumentDetail } from '@/lib/review-service';

/**
 * GET /api/documents/[id] - Fetch document detail with line items
 */
export async function GET(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  try {
    const result = await fetchDocumentDetail(params.id);

    return NextResponse.json(result);
  } catch (error) {
    console.error('Error fetching document detail:', error);
    return NextResponse.json(
      {
        error: 'Failed to fetch document detail',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}