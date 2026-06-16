'use client';

import { useDashboardStore } from '@/lib/store';
import { ArrowLeft } from 'lucide-react';
import { DocumentView } from '@/components/DocumentView';

export default function MobileDocumentView() {
  const { selectedDocument, setSelectedDocument } = useDashboardStore();

  if (!selectedDocument) return null;

  return (
    <div className="fixed inset-0 z-50 bg-background flex flex-col md:hidden">
      <button
        onClick={() => setSelectedDocument(null)}
        className="absolute top-4 left-4 z-10 p-2 rounded-md bg-background shadow-lg border"
      >
        <ArrowLeft className="h-5 w-5" />
      </button>
      <DocumentView />
    </div>
  );
}