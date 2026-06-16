import { NextRequest, NextResponse } from 'next/server';
import { getReviewStatistics } from '@/lib/review-service';

/**
 * GET /api/review/statistics - Get review statistics
 */
export async function GET(request: NextRequest) {
  try {
    const stats = await getReviewStatistics();

    return NextResponse.json(stats);
  } catch (error) {
    console.error('Error fetching review statistics:', error);
    return NextResponse.json(
      {
        error: 'Failed to fetch statistics',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}