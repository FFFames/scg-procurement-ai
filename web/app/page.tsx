'use client';

import { DocumentQueue } from '@/components/DocumentQueue';
import { DocumentView } from '@/components/DocumentView';
import { FilterBar } from '@/components/FilterBar';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import MobileDocumentView from './MobileDocumentView';
import { useDashboardStore } from '@/lib/store';
import { useEffect } from 'react';
import { Loader2 } from 'lucide-react';
import { useToast } from '@/components/Toast';

export default function Home() {
  const { fetchDocuments, loading, subscribeToUpdates, error } = useDashboardStore();
  const { addToast, ToastContainer } = useToast();

  useEffect(() => {
    fetchDocuments();
    const unsubscribe = subscribeToUpdates();

    return () => {
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (error) {
      addToast(error, 'error');
    }
  }, [error, addToast]);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-screen">
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="h-8 w-8 animate-spin text-primary" />
          <p className="text-sm text-muted-foreground">Loading documents...</p>
        </div>
      </div>
    );
  }

  return (
    <ErrorBoundary>
      <ToastContainer />
      <div className="flex flex-col h-screen bg-background">
        {/* Header */}
        <header className="border-b px-4 md:px-6 py-4">
          <h1 className="text-lg md:text-xl font-semibold text-foreground">SCG Procurement AI Dashboard</h1>
          <p className="text-sm text-muted-foreground">Review and approve OCR results</p>
        </header>

        {/* Main Content */}
        <div className="flex-1 flex overflow-hidden">
          {/* Left Sidebar - Document Queue */}
          <aside className="w-full md:w-96 border-r flex flex-col bg-muted/20">
            <FilterBar />
            <div className="flex-1 overflow-auto">
              <DocumentQueue />
            </div>
          </aside>

          {/* Right Panel - Document View - Hidden on mobile */}
          <main className="hidden md:flex flex-col flex-1 bg-background">
            <DocumentView />
          </main>
        </div>
      </div>

      {/* Mobile Document View Overlay */}
      <MobileDocumentView />
    </ErrorBoundary>
  );
}