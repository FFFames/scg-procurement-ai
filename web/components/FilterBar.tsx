'use client';

import { useDashboardStore } from '@/lib/store';
import { DocumentStatus } from '@/lib/types';
import { Search, Filter, ChevronDown, Calendar } from 'lucide-react';
import { useState, useEffect } from 'react';
import { useDebounce } from '@/lib/useDebounce';

export function FilterBar() {
  const { filters, setFilters, fetchDocuments } = useDashboardStore();
  const [showFilters, setShowFilters] = useState(false);
  const [dateFrom, setDateFrom] = useState(filters.dateFrom || '');
  const [dateTo, setDateTo] = useState(filters.dateTo || '');

  const debouncedSearch = useDebounce(filters.search, 500);

  useEffect(() => {
    fetchDocuments();
  }, [debouncedSearch]);

  const handleStatusChange = (status: DocumentStatus | 'all') => {
    setFilters({ status });
    fetchDocuments();
  };

  const handleDateFilter = () => {
    setFilters({ dateFrom, dateTo });
    fetchDocuments();
  };

  const clearDateFilter = () => {
    setDateFrom('');
    setDateTo('');
    setFilters({ dateFrom: undefined, dateTo: undefined });
    fetchDocuments();
  };

  return (
    <div className="border-b p-4 space-y-3">
      {/* Search */}
      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
        <input
          type="text"
          placeholder="Search by vendor or document type..."
          value={filters.search}
          onChange={(e) => setFilters({ search: e.target.value })}
          className="w-full pl-10 pr-4 py-2 text-sm rounded-md border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
        />
      </div>

      {/* Status Filter */}
      <div className="flex items-center gap-2">
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-md border bg-muted/50 text-sm">
          <Filter className="h-4 w-4 text-muted-foreground" />
          <span className="font-medium">Status:</span>
          <button
            onClick={() => setShowFilters(!showFilters)}
            className="flex items-center gap-1 hover:bg-background px-2 py-0.5 rounded transition-colors"
          >
            {filters.status === 'all' ? 'All' : filters.status.charAt(0).toUpperCase() + filters.status.slice(1)}
            <ChevronDown className="h-3 w-3" />
          </button>
        </div>

        {showFilters && (
          <div className="flex gap-1 flex-wrap">
            {(['all', 'pending', 'reviewing', 'approved', 'rejected'] as const).map((status) => (
              <button
                key={status}
                onClick={() => {
                  handleStatusChange(status);
                  setShowFilters(false);
                }}
                className={`px-3 py-1.5 text-sm rounded-md border transition-colors ${
                  filters.status === status
                    ? 'bg-primary text-primary-foreground border-primary'
                    : 'bg-background hover:bg-muted border-border'
                }`}
              >
                {status === 'all' ? 'All' : status.charAt(0).toUpperCase() + status.slice(1)}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Date Filter */}
      {(showFilters || dateFrom || dateTo) && (
        <div className="space-y-2 pt-2 border-t">
          <div className="flex items-center gap-2 text-sm">
            <Calendar className="h-4 w-4 text-muted-foreground" />
            <span className="font-medium">Date Range:</span>
          </div>
          <div className="flex gap-2">
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="flex-1 px-3 py-1.5 text-sm rounded-md border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
            />
            <span className="text-muted-foreground self-center">-</span>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="flex-1 px-3 py-1.5 text-sm rounded-md border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>
          <div className="flex gap-2">
            <button
              onClick={handleDateFilter}
              className="px-3 py-1.5 text-sm bg-primary text-primary-foreground rounded-md hover:bg-primary/90 transition-colors"
            >
              Apply
            </button>
            {(dateFrom || dateTo) && (
              <button
                onClick={clearDateFilter}
                className="px-3 py-1.5 text-sm bg-muted hover:bg-muted/80 rounded-md transition-colors"
              >
                Clear
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}