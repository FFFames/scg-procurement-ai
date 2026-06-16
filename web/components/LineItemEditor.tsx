'use client';

import { LineItem } from '@/lib/types';
import { useState } from 'react';
import { Package, Check, X, Pencil, Save, Search } from 'lucide-react';
import { cn } from '@/lib/utils';

interface LineItemEditorProps {
  item: LineItem;
  availableSKUs: Array<{ id: string; code: string; name: string }>;
  onSave: (itemId: string, updates: Partial<LineItem>) => void;
  onCancel: () => void;
}

export function LineItemEditor({ item, availableSKUs, onSave, onCancel }: LineItemEditorProps) {
  const [isEditing, setIsEditing] = useState(false);
  const [itemForm, setItemForm] = useState({
    item_name: item.item_name,
    quantity: item.quantity,
    unit: item.unit,
    sku_code: item.sku_code || '',
    sku_name: item.sku_name || '',
  });
  const [skuSearch, setSkuSearch] = useState('');
  const [showSkuDropdown, setShowSkuDropdown] = useState(false);

  const filteredSKUs = availableSKUs.filter((sku) =>
    sku.code.toLowerCase().includes(skuSearch.toLowerCase()) ||
    sku.name.toLowerCase().includes(skuSearch.toLowerCase())
  );

  const handleSave = () => {
    const selectedSKU = availableSKUs.find((sku) => sku.code === itemForm.sku_code);
    onSave(item.id, {
      ...itemForm,
      sku_id: selectedSKU?.id || null,
      sku_name: selectedSKU?.name || itemForm.sku_name,
      match_status: selectedSKU ? 'manual' : 'none',
    });
    setIsEditing(false);
  };

  const handleSKUSelect = (sku: { id: string; code: string; name: string }) => {
    setItemForm({ ...itemForm, sku_code: sku.code, sku_name: sku.name });
    setShowSkuDropdown(false);
  };

  return (
    <div className="p-3 bg-muted/50 rounded-md space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-muted-foreground">Line #{item.line_number}</span>
        <button
          onClick={() => (isEditing ? onCancel() : setIsEditing(!isEditing))}
          className="p-1 hover:bg-background rounded transition-colors"
        >
          {isEditing ? <X className="h-4 w-4" /> : <Pencil className="h-4 w-4" />}
        </button>
      </div>

      {!isEditing ? (
        <div className="space-y-2">
          <div>
            <div className="text-xs text-muted-foreground mb-1">Item Name</div>
            <div className="text-sm font-medium">{item.item_name}</div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <div className="text-xs text-muted-foreground mb-1">Quantity</div>
              <div className="text-sm">
                {item.quantity} {item.unit}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted-foreground mb-1">Confidence</div>
              <div className={cn('text-sm font-medium', getConfidenceColor(item.ocr_confidence))}>
                {(item.ocr_confidence * 100).toFixed(1)}%
              </div>
            </div>
          </div>
          <div>
            <div className="text-xs text-muted-foreground mb-1">Matched SKU</div>
            <div className="flex items-center gap-2">
              <Package className="h-4 w-4 text-muted-foreground" />
              {item.sku_code ? (
                <div>
                  <div className="text-sm font-medium">{item.sku_code}</div>
                  {item.sku_name && <div className="text-xs text-muted-foreground">{item.sku_name}</div>}
                </div>
              ) : (
                <span className="text-sm text-muted-foreground italic">No match</span>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-2">
          <div>
            <label className="text-xs text-muted-foreground mb-1 block">Item Name</label>
            <input
              type="text"
              value={itemForm.item_name}
              onChange={(e) => setItemForm({ ...itemForm, item_name: e.target.value })}
              className="w-full px-2 py-1 text-sm rounded border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-xs text-muted-foreground mb-1 block">Quantity</label>
              <input
                type="number"
                value={itemForm.quantity}
                onChange={(e) => setItemForm({ ...itemForm, quantity: Number(e.target.value) })}
                className="w-full px-2 py-1 text-sm rounded border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
            <div>
              <label className="text-xs text-muted-foreground mb-1 block">Unit</label>
              <input
                type="text"
                value={itemForm.unit}
                onChange={(e) => setItemForm({ ...itemForm, unit: e.target.value })}
                className="w-full px-2 py-1 text-sm rounded border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
              />
            </div>
          </div>
          <div>
            <label className="text-xs text-muted-foreground mb-1 block">Select SKU</label>
            <div className="relative">
              <div className="relative">
                <Search className="absolute left-2 top-1/2 -translate-y-1/2 h-3 w-3 text-muted-foreground" />
                <input
                  type="text"
                  placeholder="Search SKU code or name..."
                  value={skuSearch}
                  onChange={(e) => {
                    setSkuSearch(e.target.value);
                    setShowSkuDropdown(true);
                  }}
                  onFocus={() => setShowSkuDropdown(true)}
                  className="w-full pl-7 pr-2 py-1 text-sm rounded border border-input bg-background focus:outline-none focus:ring-2 focus:ring-ring"
                />
              </div>
              {showSkuDropdown && (
                <div className="absolute z-10 w-full mt-1 max-h-40 overflow-auto bg-background border rounded-md shadow-lg">
                  {filteredSKUs.length === 0 ? (
                    <div className="p-2 text-sm text-muted-foreground">No SKUs found</div>
                  ) : (
                    filteredSKUs.map((sku) => (
                      <button
                        key={sku.id}
                        onClick={() => handleSKUSelect(sku)}
                        className="w-full px-2 py-1 text-left text-sm hover:bg-muted transition-colors"
                      >
                        <div className="font-medium">{sku.code}</div>
                        <div className="text-xs text-muted-foreground">{sku.name}</div>
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>
            {itemForm.sku_code && (
              <div className="mt-1 text-sm">
                <span className="font-medium">{itemForm.sku_code}</span>
                {itemForm.sku_name && <span className="text-muted-foreground ml-1">- {itemForm.sku_name}</span>}
              </div>
            )}
          </div>
          <div className="flex gap-2 pt-2">
            <button
              onClick={handleSave}
              className="flex-1 px-3 py-1.5 text-sm bg-primary text-primary-foreground rounded-md hover:bg-primary/90 transition-colors flex items-center justify-center gap-1"
            >
              <Save className="h-4 w-4" />
              Save
            </button>
            <button
              onClick={() => setIsEditing(false)}
              className="px-3 py-1.5 text-sm bg-muted hover:bg-muted/80 rounded-md transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function getConfidenceColor(score: number): string {
  if (score >= 0.9) return 'text-green-600';
  if (score >= 0.7) return 'text-yellow-600';
  return 'text-red-600';
}