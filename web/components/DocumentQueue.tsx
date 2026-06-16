'use client';

import { useDashboardStore } from '@/lib/store';
import { cn } from '@/lib/utils';
import { FileText, Calendar, Building2, DollarSign, CheckCircle2, XCircle, Clock, Eye } from 'lucide-react';
import { formatDate, formatCurrency, formatConfidence, getConfidenceColor } from '@/lib/utils';
import { Pagination } from './Pagination';

export function DocumentQueue() {
  const { documents, selectedDocument, loading, setSelectedDocument } = useDashboardStore();

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary"></div>
      </div>
    );
  }

  if (documents.length === 0) {
    return (
      <div className="text-center py-12">
        <FileText className="mx-auto h-12 w-12 text-muted-foreground" />
        <h3 className="mt-2 text-sm font-semibold text-foreground">No documents</h3>
        <p className="mt-1 text-sm text-muted-foreground">Get started by adding documents to review.</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full">
      <div className="flex-1 overflow-auto space-y-2 p-4">
        {documents.map((doc) => (
          <div
            key={doc.id}
            className={cn(
              "p-4 rounded-lg border cursor-pointer transition-all hover:shadow-md",
              selectedDocument?.id === doc.id
                ? "border-primary bg-primary/5"
                : "border-border hover:border-primary/50"
            )}
            onClick={() => setSelectedDocument(doc)}
          >
            <div className="flex items-start justify-between">
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <FileText className="h-4 w-4 text-muted-foreground" />
                  <span className="font-medium text-sm">{doc.document_type}</span>
                  <StatusBadge status={doc.status} />
                </div>

                <div className="flex items-center gap-1 text-xs text-muted-foreground mb-2">
                  <Building2 className="h-3 w-3" />
                  <span className="truncate">{doc.vendor_name}</span>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="flex items-center gap-1">
                    <Calendar className="h-3 w-3 text-muted-foreground" />
                    <span>{formatDate(doc.document_date)}</span>
                  </div>
                  <div className="flex items-center gap-1">
                    <DollarSign className="h-3 w-3 text-muted-foreground" />
                    <span>{formatCurrency(doc.total_amount)}</span>
                  </div>
                </div>

                <div className="mt-2 flex items-center gap-1 text-xs">
                  <span className="text-muted-foreground">OCR Confidence:</span>
                  <span className={cn("font-medium", getConfidenceColor(doc.ocr_confidence))}>
                    {formatConfidence(doc.ocr_confidence)}
                  </span>
                </div>
              </div>

              <button className="ml-2 p-2 rounded-md hover:bg-muted transition-colors">
                <Eye className="h-4 w-4 text-muted-foreground" />
              </button>
            </div>
          </div>
        ))}
      </div>
      <Pagination />
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const config = {
    pending: { icon: Clock, label: 'Pending', className: 'bg-yellow-100 text-yellow-800' },
    reviewing: { icon: Clock, label: 'Reviewing', className: 'bg-blue-100 text-blue-800' },
    approved: { icon: CheckCircle2, label: 'Approved', className: 'bg-green-100 text-green-800' },
    rejected: { icon: XCircle, label: 'Rejected', className: 'bg-red-100 text-red-800' },
  };

  const { icon: Icon, label, className } = config[status as keyof typeof config] || config.pending;

  return (
    <span className={cn("inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium", className)}>
      <Icon className="h-3 w-3" />
      {label}
    </span>
  );
}