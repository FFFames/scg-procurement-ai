'use client';

import { Document } from '@/lib/types';
import { FileText, Calendar, Building2, DollarSign, AlertCircle } from 'lucide-react';
import { formatDate, formatCurrency, formatConfidence, getConfidenceColor } from '@/lib/utils';
import { cn } from '@/lib/utils';

export function DocumentDetail({ document }: { document: Document }) {
  return (
    <div className="p-4 space-y-6">
      {/* Document Image */}
      {document.image_url && (
        <div className="rounded-lg border overflow-hidden">
          <img
            src={document.image_url}
            alt={document.document_type}
            className="w-full h-auto object-cover"
          />
        </div>
      )}

      {/* Metadata */}
      <div className="space-y-4">
        <h3 className="text-sm font-semibold text-foreground">Document Metadata</h3>

        <div className="grid grid-cols-2 gap-4 text-sm">
          <DetailItem
            icon={FileText}
            label="Document Type"
            value={document.document_type}
          />
          <DetailItem
            icon={Building2}
            label="Vendor Name"
            value={document.vendor_name}
          />
          <DetailItem
            icon={Calendar}
            label="Document Date"
            value={formatDate(document.document_date)}
          />
          <DetailItem
            icon={DollarSign}
            label="Total Amount"
            value={formatCurrency(document.total_amount)}
          />
        </div>

        {/* OCR Confidence */}
        <div className="p-3 rounded-lg border bg-muted/50">
          <div className="flex items-center justify-between mb-2">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 text-muted-foreground" />
              <span className="text-sm font-medium">OCR Confidence</span>
            </div>
            <span className={cn("text-sm font-semibold", getConfidenceColor(document.ocr_confidence))}>
              {formatConfidence(document.ocr_confidence)}
            </span>
          </div>

          {/* Confidence Bar */}
          <div className="w-full bg-secondary rounded-full h-2 overflow-hidden">
            <div
              className={cn(
                "h-full transition-all duration-500",
                document.ocr_confidence >= 0.9
                  ? "bg-green-500"
                  : document.ocr_confidence >= 0.7
                  ? "bg-yellow-500"
                  : "bg-red-500"
              )}
              style={{ width: `${document.ocr_confidence * 100}%` }}
            />
          </div>
        </div>

        {/* Timestamps */}
        <div className="grid grid-cols-2 gap-4 text-xs text-muted-foreground">
          <div>
            <span className="font-medium">Created:</span> {new Date(document.created_at).toLocaleString('th-TH')}
          </div>
          <div>
            <span className="font-medium">Updated:</span> {new Date(document.updated_at).toLocaleString('th-TH')}
          </div>
        </div>
      </div>

      {/* Line Items Summary */}
      {document.line_items && document.line_items.length > 0 && (
        <div className="space-y-4">
          <h3 className="text-sm font-semibold text-foreground">Line Items Summary</h3>
          <div className="text-sm space-y-2">
            <div className="flex justify-between">
              <span className="text-muted-foreground">Total Items:</span>
              <span className="font-medium">{document.line_items.length}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Auto-matched:</span>
              <span className="font-medium text-green-600">
                {document.line_items.filter(i => i.match_status === 'auto').length}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">Manual match:</span>
              <span className="font-medium text-blue-600">
                {document.line_items.filter(i => i.match_status === 'manual').length}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted-foreground">No match:</span>
              <span className="font-medium text-gray-600">
                {document.line_items.filter(i => i.match_status === 'none').length}
              </span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function DetailItem({ icon: Icon, label, value }: { icon: any; label: string; value: string }) {
  return (
    <div className="flex items-start gap-2">
      <Icon className="h-4 w-4 text-muted-foreground mt-0.5 flex-shrink-0" />
      <div className="flex-1 min-w-0">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className="text-sm font-medium truncate">{value}</div>
      </div>
    </div>
  );
}