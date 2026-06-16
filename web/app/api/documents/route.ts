import { NextRequest, NextResponse } from 'next/server';
import { fetchDocumentQueue } from '@/lib/review-service';

/**
 * GET /api/documents - Fetch document queue with filters and pagination
 *
 * Query params:
 * - status: 'pending' | 'under_review' | 'approved' | 'rejected' | 'all' (default: 'pending')
 * - page: number (default: 1)
 * - pageSize: number (default: 20)
 * - search: string (search by vendor name or document type)
 * - dateFrom: string (ISO date)
 * - dateTo: string (ISO date)
 */
export async function GET(request: NextRequest) {
  try {
    const searchParams = request.nextUrl.searchParams;

    const filters = {
      status: (searchParams.get('status') as any) || 'pending',
      page: parseInt(searchParams.get('page') || '1', 10),
      pageSize: parseInt(searchParams.get('pageSize') || '20', 10),
      search: searchParams.get('search') || undefined,
      dateFrom: searchParams.get('dateFrom') || undefined,
      dateTo: searchParams.get('dateTo') || undefined,
    };

    const result = await fetchDocumentQueue(filters);

    return NextResponse.json(result);
  } catch (error) {
    console.error('Error fetching document queue:', error);
    return NextResponse.json(
      {
        error: 'Failed to fetch documents',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}