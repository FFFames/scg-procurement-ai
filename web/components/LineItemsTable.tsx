'use client';

import { Document } from '@/lib/types';
import { formatCurrency } from '@/lib/utils';
import { Package, Scale, Hash, CheckCircle2, XCircle, AlertCircle } from 'lucide-react';
import { MatchStatus } from '@/lib/types';
import { cn } from '@/lib/utils';

export function LineItemsTable({ document }: { document: Document }) {
  if (!document.line_items || document.line_items.length === 0) {
    return (
      <div className="text-center py-12">
        <Package className="mx-auto h-12 w-12 text-muted-foreground" />
        <h3 className="mt-2 text-sm font-semibold text-foreground">No line items</h3>
        <p className="mt-1 text-sm text-muted-foreground">This document has no line items to review.</p>
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b">
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">#</th>
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">Item Name</th>
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">SKU</th>
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">Quantity</th>
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">Match</th>
            <th className="text-left px-4 py-3 text-xs font-medium text-muted-foreground">Confidence</th>
          </tr>
        </thead>
        <tbody>
          {document.line_items.map((item) => (
            <tr key={item.id} className="border-b hover:bg-muted/50">
              <td className="px-4 py-3 text-xs font-medium">
                <div className="flex items-center gap-1">
                  <Hash className="h-3 w-3 text-muted-foreground" />
                  {item.line_number}
                </div>
              </td>
              <td className="px-4 py-3 text-sm">{item.item_name}</td>
              <td className="px-4 py-3 text-xs">
                <div className="flex items-center gap-1">
                  <Package className="h-3 w-3 text-muted-foreground" />
                  {item.sku_code || <span className="text-muted-foreground italic">None</span>}
                </div>
                {item.sku_name && (
                  <div className="text-xs text-muted-foreground mt-0.5">{item.sku_name}</div>
                )}
              </td>
              <td className="px-4 py-3 text-sm">
                <div className="flex items-center gap-1">
                  <Scale className="h-3 w-3 text-muted-foreground" />
                  {item.quantity} {item.unit}
                </div>
              </td>
              <td className="px-4 py-3">
                <MatchBadge status={item.match_status} />
              </td>
              <td className="px-4 py-3 text-xs">
                <ConfidenceScore score={item.ocr_confidence} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function MatchBadge({ status }: { status: MatchStatus }) {
  const config = {
    auto: { icon: CheckCircle2, label: 'Auto', className: 'bg-green-100 text-green-800' },
    manual: { icon: CheckCircle2, label: 'Manual', className: 'bg-blue-100 text-blue-800' },
    none: { icon: XCircle, label: 'None', className: 'bg-gray-100 text-gray-800' },
  };

  const { icon: Icon, label, className } = config[status];

  return (
    <span className={cn("inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs font-medium", className)}>
      <Icon className="h-3 w-3" />
      {label}
    </span>
  );
}

function ConfidenceScore({ score }: { score: number }) {
  const percentage = (score * 100).toFixed(1);
  let color = 'text-red-600';
  if (score >= 0.9) color = 'text-green-600';
  else if (score >= 0.7) color = 'text-yellow-600';

  return (
    <div className="flex items-center gap-1">
      <AlertCircle className={cn("h-3 w-3", color)} />
      <span className={cn("font-medium", color)}>{percentage}%</span>
    </div>
  );
}