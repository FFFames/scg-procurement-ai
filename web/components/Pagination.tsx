'use client';

import { useDashboardStore } from '@/lib/store';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { cn } from '@/lib/utils';

export function Pagination() {
  const { pagination, setPagination, fetchDocuments } = useDashboardStore();
  const totalPages = Math.ceil(pagination.total / pagination.pageSize);

  if (totalPages <= 1) return null;

  const handlePageChange = (newPage: number) => {
    setPagination({ page: newPage });
    fetchDocuments();
  };

  return (
    <div className="flex items-center justify-between px-4 py-3 border-t">
      <div className="text-sm text-muted-foreground">
        Showing {((pagination.page - 1) * pagination.pageSize) + 1} to{' '}
        {Math.min(pagination.page * pagination.pageSize, pagination.total)} of {pagination.total}
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={() => handlePageChange(pagination.page - 1)}
          disabled={pagination.page === 1}
          className={cn(
            'p-2 rounded-md transition-colors',
            pagination.page === 1
              ? 'opacity-50 cursor-not-allowed'
              : 'hover:bg-muted'
          )}
        >
          <ChevronLeft className="h-4 w-4" />
        </button>

        <div className="flex gap-1">
          {Array.from({ length: Math.min(totalPages, 5) }, (_, i) => {
            let pageNum;
            if (totalPages <= 5) {
              pageNum = i + 1;
            } else if (pagination.page <= 3) {
              pageNum = i + 1;
            } else if (pagination.page >= totalPages - 2) {
              pageNum = totalPages - 4 + i;
            } else {
              pageNum = pagination.page - 2 + i;
            }

            return (
              <button
                key={pageNum}
                onClick={() => handlePageChange(pageNum)}
                className={cn(
                  'w-8 h-8 rounded-md text-sm transition-colors',
                  pagination.page === pageNum
                    ? 'bg-primary text-primary-foreground'
                    : 'hover:bg-muted'
                )}
              >
                {pageNum}
              </button>
            );
          })}
        </div>

        <button
          onClick={() => handlePageChange(pagination.page + 1)}
          disabled={pagination.page === totalPages}
          className={cn(
            'p-2 rounded-md transition-colors',
            pagination.page === totalPages
              ? 'opacity-50 cursor-not-allowed'
              : 'hover:bg-muted'
          )}
        >
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}