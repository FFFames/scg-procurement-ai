'use client';

import { useDashboardStore } from '@/lib/store';
import { cn, formatDate, formatCurrency, formatConfidence, getConfidenceColor } from '@/lib/utils';
import { ArrowLeft, FileText, Building2, Calendar, DollarSign, CheckCircle2, XCircle, Clock, Trash2 } from 'lucide-react';
import { useState, useEffect } from 'react';
import { LineItem } from '@/lib/types';
import { DocumentDetail } from './DocumentDetail';
import { LineItemsTable } from './LineItemsTable';

export function DocumentView() {
  const { selectedDocument, setSelectedDocument, updateDocumentStatus, deleteDocument, fetchLineItems, updateLineItem, fetchAvailableSKUs, availableSKUs } = useDashboardStore();
  const [showDetails, setShowDetails] = useState(false);

  useEffect(() => {
    if (selectedDocument?.id) {
      fetchLineItems(selectedDocument.id);
      fetchAvailableSKUs();
    }
  }, [selectedDocument?.id]);

  if (!selectedDocument) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-center">
        <FileText className="h-12 w-12 text-muted-foreground mb-4" />
        <h3 className="text-sm font-semibold text-foreground">Select a document</h3>
        <p className="mt-1 text-sm text-muted-foreground">Choose a document from the queue to review.</p>
      </div>
    );
  }

  const handleApprove = async () => {
    await updateDocumentStatus(selectedDocument.id, 'approved');
  };

  const handleReject = async () => {
    await updateDocumentStatus(selectedDocument.id, 'rejected');
  };

  const handleDelete = async () => {
    if (confirm('Are you sure you want to delete this document?')) {
      await deleteDocument(selectedDocument.id);
    }
  };

  const handleLineItemUpdate = async (itemId: string, updates: Partial<LineItem>) => {
    await updateLineItem(itemId, updates);
  };

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="border-b p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <button
              onClick={() => setSelectedDocument(null)}
              className="p-2 rounded-md hover:bg-muted transition-colors"
            >
              <ArrowLeft className="h-5 w-5" />
            </button>
            <h2 className="text-lg font-semibold">Document Details</h2>
          </div>

          <div className="flex items-center gap-2">
            <StatusBadge status={selectedDocument.status} />
          </div>
        </div>

        {/* Document Info */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
          <InfoItem icon={FileText} label="Type" value={selectedDocument.document_type} />
          <InfoItem icon={Building2} label="Vendor" value={selectedDocument.vendor_name} />
          <InfoItem icon={Calendar} label="Date" value={formatDate(selectedDocument.document_date)} />
          <InfoItem icon={DollarSign} label="Total" value={formatCurrency(selectedDocument.total_amount)} />
        </div>

        <div className="flex items-center gap-2 text-xs">
          <span className="text-muted-foreground">OCR Confidence:</span>
          <span className={cn("font-medium", getConfidenceColor(selectedDocument.ocr_confidence))}>
            {formatConfidence(selectedDocument.ocr_confidence)}
          </span>
        </div>
      </div>

      {/* Toggle Details */}
      <div className="border-b px-4 py-2">
        <button
          onClick={() => setShowDetails(!showDetails)}
          className="text-sm font-medium text-primary hover:underline"
        >
          {showDetails ? 'Hide' : 'Show'} Document Details
        </button>
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {showDetails ? (
          <DocumentDetail document={selectedDocument} />
        ) : (
          <LineItemsTable document={selectedDocument} />
        )}
      </div>

      {/* Footer Actions */}
      <div className="border-t p-4 flex justify-between items-center">
        <button
          onClick={handleDelete}
          className="px-4 py-2 text-sm text-destructive hover:bg-destructive/10 rounded-md transition-colors"
        >
          <div className="flex items-center gap-2">
            <Trash2 className="h-4 w-4" />
            Delete
          </div>
        </button>

        <div className="flex gap-2">
          <button
            onClick={handleReject}
            className="px-4 py-2 text-sm bg-destructive text-destructive-foreground hover:bg-destructive/90 rounded-md transition-colors"
          >
            <div className="flex items-center gap-2">
              <XCircle className="h-4 w-4" />
              Reject
            </div>
          </button>

          <button
            onClick={handleApprove}
            className="px-4 py-2 text-sm bg-primary text-primary-foreground hover:bg-primary/90 rounded-md transition-colors"
          >
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4" />
              Approve
            </div>
          </button>
        </div>
      </div>
    </div>
  );
}

function InfoItem({ icon: Icon, label, value }: { icon: any; label: string; value: string }) {
  return (
    <div className="flex items-center gap-2">
      <Icon className="h-4 w-4 text-muted-foreground" />
      <div className="flex flex-col">
        <span className="text-xs text-muted-foreground">{label}</span>
        <span className="font-medium">{value}</span>
      </div>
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
    <span className={cn("inline-flex items-center gap-1 px-3 py-1 rounded-full text-xs font-medium", className)}>
      <Icon className="h-3 w-3" />
      {label}
    </span>
  );
}