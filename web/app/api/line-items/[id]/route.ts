import { NextRequest, NextResponse } from 'next/server';
import { updateLineItem } from '@/lib/review-service';

/**
 * PATCH /api/line-items/[id] - Update line item
 *
 * Body: {
 *   item_name?: string,
 *   quantity?: number,
 *   unit?: string,
 *   sku_id?: string,
 *   sku_code?: string,
 *   sku_name?: string,
 *   match_status?: 'auto' | 'manual' | 'none',
 *   match_score?: number
 * }
 */
export async function PATCH(
  request: NextRequest,
  { params }: { params: { id: string } }
) {
  try {
    const body = await request.json();
    const { reason, ...updates } = body;

    if (Object.keys(updates).length === 0) {
      return NextResponse.json(
        { error: 'At least one field to update is required' },
        { status: 400 }
      );
    }

    await updateLineItem(params.id, updates, reason);

    return NextResponse.json({ success: true });
  } catch (error) {
    console.error('Error updating line item:', error);
    return NextResponse.json(
      {
        error: 'Failed to update line item',
        message: error instanceof Error ? error.message : 'Unknown error',
      },
      { status: 500 }
    );
  }
}