#!/usr/bin/env ts-node
/**
 * Seed script for SCG Procurement AI
 *
 * Inserts test data: SKUs, documents, line items, and review actions
 */

import { createClient } from '@supabase/supabase-js';

const supabaseUrl = process.env.SUPABASE_URL || 'https://vwavtmatixcqamqtrall.supabase.co';
const supabaseKey = process.env.SUPABASE_ANON_KEY || process.env.SUPABASE_SERVICE_ROLE_KEY || '';

if (!supabaseKey) {
  console.error('Missing SUPABASE_ANON_KEY or SUPABASE_SERVICE_ROLE_KEY environment variable');
  process.exit(1);
}

const supabase = createClient(supabaseUrl, supabaseKey);

async function seedData() {
  console.log('Starting seed...');

  // Insert SKUs
  console.log('Inserting SKUs...');
  const skus = [
    { sku_code: 'SKU-001', name: 'เส้นใยเหล็ก', category: 'วัสดุก่อสร้าง', unit: 'กก.', price: 45.00 },
    { sku_code: 'SKU-002', name: 'ปูนซีเมนต์ 1 ถุง', category: 'วัสดุก่อสร้าง', unit: 'ถุง', price: 120.00 },
    { sku_code: 'SKU-003', name: 'หินปูนขนาด 1x1', category: 'วัสดุก่อสร้าง', unit: 'ก้อน', price: 35.00 },
    { sku_code: 'SKU-004', name: 'ทรายทะเล', category: 'วัสดุก่อสร้าง', unit: 'ลูกบาศก์เมตร', price: 800.00 },
    { sku_code: 'SKU-005', name: 'เหล็กเส้นเครื่องมือ', category: 'วัสดุก่อสร้าง', unit: 'ม.', price: 18.00 },
  ];

  const { data: insertedSkus, error: skuError } = await supabase
    .from('skus')
    .upsert(skus, { onConflict: 'sku_code' })
    .select();

  if (skuError) {
    console.error('Error inserting SKUs:', skuError);
    return;
  }

  console.log(`Inserted ${insertedSkus?.length || 0} SKUs`);

  // Get SKU IDs for referencing
  const skuMap = new Map<string, string>();
  if (insertedSkus) {
    insertedSkus.forEach(sku => skuMap.set(sku.sku_code, sku.id));
  }

  // Insert documents
  console.log('Inserting documents...');
  const documents = [
    {
      document_type: 'invoice',
      vendor_name: 'บริษัท ไทยคอนกรีต จำกัด',
      document_date: '2025-12-01',
      total_amount: 5000.00,
      status: 'pending' as const,
      ocr_confidence: 0.95,
      image_url: null,
    },
    {
      document_type: 'purchase_order',
      vendor_name: 'บริษัท เหล็กไทย จำกัด',
      document_date: '2025-12-02',
      total_amount: 3200.00,
      status: 'under_review' as const,
      ocr_confidence: 0.88,
      image_url: null,
    },
    {
      document_type: 'invoice',
      vendor_name: 'บริษัท ทรายสะอาด จำกัด',
      document_date: '2025-12-03',
      total_amount: 1500.00,
      status: 'pending' as const,
      ocr_confidence: 0.92,
      image_url: null,
    },
  ];

  const { data: insertedDocs, error: docError } = await supabase
    .from('documents')
    .insert(documents)
    .select();

  if (docError) {
    console.error('Error inserting documents:', docError);
    return;
  }

  console.log(`Inserted ${insertedDocs?.length || 0} documents`);

  // Insert line items
  console.log('Inserting line items...');
  if (!insertedDocs || insertedDocs.length === 0) {
    console.log('No documents to attach line items to');
    return;
  }

  const lineItems = [
    // Document 1 line items
    {
      document_id: insertedDocs[0].id,
      line_number: 1,
      item_name: 'ปูนซีเมนต์ 1 ถุง',
      quantity: 20,
      unit: 'ถุง',
      ocr_confidence: 0.98,
      sku_id: skuMap.get('SKU-002') || null,
      sku_code: 'SKU-002',
      sku_name: 'ปูนซีเมนต์ 1 ถุง',
      match_status: 'auto' as const,
      match_score: 0.95,
    },
    {
      document_id: insertedDocs[0].id,
      line_number: 2,
      item_name: 'เส้นใยเหล็ก',
      quantity: 50,
      unit: 'กก.',
      ocr_confidence: 0.92,
      sku_id: skuMap.get('SKU-001') || null,
      sku_code: 'SKU-001',
      sku_name: 'เส้นใยเหล็ก',
      match_status: 'auto' as const,
      match_score: 0.88,
    },

    // Document 2 line items
    {
      document_id: insertedDocs[1].id,
      line_number: 1,
      item_name: 'เหล็กเส้นเครื่องมือ',
      quantity: 100,
      unit: 'ม.',
      ocr_confidence: 0.90,
      sku_id: skuMap.get('SKU-005') || null,
      sku_code: 'SKU-005',
      sku_name: 'เหล็กเส้นเครื่องมือ',
      match_status: 'auto' as const,
      match_score: 0.85,
    },
    {
      document_id: insertedDocs[1].id,
      line_number: 2,
      item_name: 'หินปูนขนาด 1x1',
      quantity: 10,
      unit: 'ก้อน',
      ocr_confidence: 0.85,
      sku_id: skuMap.get('SKU-003') || null,
      sku_code: 'SKU-003',
      sku_name: 'หินปูนขนาด 1x1',
      match_status: 'auto' as const,
      match_score: 0.80,
    },

    // Document 3 line items
    {
      document_id: insertedDocs[2].id,
      line_number: 1,
      item_name: 'ทรายทะเล',
      quantity: 2,
      unit: 'ลูกบาศก์เมตร',
      ocr_confidence: 0.95,
      sku_id: skuMap.get('SKU-004') || null,
      sku_code: 'SKU-004',
      sku_name: 'ทรายทะเล',
      match_status: 'auto' as const,
      match_score: 0.92,
    },
  ];

  const { data: insertedItems, error: itemsError } = await supabase
    .from('line_items')
    .insert(lineItems)
    .select();

  if (itemsError) {
    console.error('Error inserting line items:', itemsError);
    return;
  }

  console.log(`Inserted ${insertedItems?.length || 0} line items`);

  console.log('Seed completed successfully!');
}

seedData().catch(console.error);