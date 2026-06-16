#!/usr/bin/env python3
"""
Seed the SKU reference database with 1,000+ synthetic procurement SKUs.

Generates realistic Thai/English product data across multiple categories
(building materials, office supplies, electronics, furniture, safety, tools,
cleaning, food/beverage), validates each via Pydantic, then writes to:
  - PostgreSQL/Supabase (if connection available)
  - JSON file (always, for offline use and reproducibility)

Usage:
    # Generate + seed to DB
    python scripts/seed_sku_database.py --count 1200

    # Generate + export JSON only (offline)
    python scripts/seed_sku_database.py --count 1200 --json-only

    # Use a specific seed for reproducibility
    python scripts/seed_sku_database.py --count 1200 --seed 42 --json-only
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from ml_tools.matching.models import SKU, SKUBatch

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

OUTPUT_DIR = PROJECT_ROOT / "data" / "sku_master"

# ===========================================================================
# Product catalogue — curated Thai procurement items
# Each entry: (name_th, name_en, category, subcategory, unit, price_lo, price_hi)
# ===========================================================================

_BASE_PRODUCTS: List[Tuple[str, str, str, str, str, float, float]] = [
    # --- Building Materials (BLD) ---
    ("ปูนซีเมนต์ผสม", "Mixed Cement", "building_materials", "cement", "ถุง", 180, 280),
    ("ปูนซีเมนต์ปอร์ตแลนด์", "Portland Cement", "building_materials", "cement", "ถุง", 200, 320),
    ("ทรายก่อสร้าง", "Construction Sand", "building_materials", "aggregate", "คิว", 400, 800),
    ("หินคลุก", "Crushed Stone", "building_materials", "aggregate", "คิว", 350, 650),
    ("อิฐมอญ", "Concrete Brick", "building_materials", "brick", "ก้อน", 8, 18),
    ("บล็อกคอนกรีต", "Concrete Block", "building_materials", "brick", "ก้อน", 12, 25),
    ("เหล็กข้ออ้อย", "Deformed Steel Bar", "building_materials", "steel", "เส้น", 60, 150),
    ("เหล็กกล่อง", "Square Steel Tube", "building_materials", "steel", "เส้น", 120, 350),
    ("ไม้กระดาน", "Timber Board", "building_materials", "wood", "แผ่น", 80, 250),
    ("ไม้อัด", "Plywood Sheet", "building_materials", "wood", "แผ่น", 180, 450),
    ("แผ่นยิปซั่ม", "Gypsum Board", "building_materials", "panel", "แผ่น", 120, 300),
    ("แผ่นซีเมนต์บอร์ด", "Cement Board", "building_materials", "panel", "แผ่น", 150, 380),
    ("สีทาอาคาร", "Building Paint", "building_materials", "paint", "แกลลอน", 350, 1200),
    ("สีรองพื้น", "Primer Paint", "building_materials", "paint", "แกลลอน", 250, 600),
    ("ทาสีกันสนิม", "Anti-Rust Paint", "building_materials", "paint", "แกลลอน", 280, 700),
    ("กาวทาพื้น", "Floor Adhesive", "building_materials", "adhesive", "แกลลอน", 180, 500),
    ("กระเบื้องยาง", "Rubber Tile", "building_materials", "flooring", "แผ่น", 60, 180),
    ("กระเบื้องเซรามิก", "Ceramic Tile", "building_materials", "flooring", "แผ่น", 45, 150),
    ("ลามินเนตพื้น", "Laminate Flooring", "building_materials", "flooring", "แผ่น", 80, 220),
    ("หลังคาเมทัลชีท", "Metal Roof Sheet", "building_materials", "roofing", "แผ่น", 120, 350),
    ("แผ่นหลังคาโพลีคาร์บอเนต", "Polycarbonate Roof", "building_materials", "roofing", "แผ่น", 200, 500),
    ("ท่อ PVC", "PVC Pipe", "building_materials", "plumbing", "เส้น", 45, 180),
    ("ท่อ PPR", "PPR Pipe", "building_materials", "plumbing", "เส้น", 60, 220),
    ("อุปกรณ์ประปา", "Plumbing Fitting", "building_materials", "plumbing", "ชิ้น", 15, 120),
    ("ฝักท่อ", "Pipe Insulation", "building_materials", "insulation", "เมตร", 25, 80),
    ("ฉนวนความร้อน", "Thermal Insulation", "building_materials", "insulation", "แผ่น", 80, 250),
    ("น้ำยาเชื่อมคอนกรีต", "Concrete Bonding Agent", "building_materials", "chemical", "แกลลอน", 150, 400),
    ("ซิลิโคนยาแนว", "Silicone Sealant", "building_materials", "sealant", "ขวด", 45, 150),
    ("โฟมขยายยาแนว", "Polyurethane Foam", "building_materials", "sealant", "กระป๋อง", 80, 220),
    ("ตะแกรงเหล็ก", "Steel Wire Mesh", "building_materials", "steel", "แผ่น", 50, 200),

    # --- Office Supplies (OFF) ---
    ("กระดาษถ่ายเอกสาร A4", "A4 Copy Paper", "office_supplies", "paper", "รีม", 80, 150),
    ("กระดาษถ่ายเอกสาร A3", "A3 Copy Paper", "office_supplies", "paper", "รีม", 160, 280),
    ("กระดาษ F4", "F4 Legal Paper", "office_supplies", "paper", "รีม", 90, 170),
    ("ปากกาลูกลื่น 0.5mm", "Ballpoint Pen 0.5mm", "office_supplies", "pen", "แท่ง", 8, 25),
    ("ปากกาลูกลื่น 0.7mm", "Ballpoint Pen 0.7mm", "office_supplies", "pen", "แท่ง", 8, 25),
    ("ปากกาเจล", "Gel Pen", "office_supplies", "pen", "แท่ง", 12, 35),
    ("ดินสอ 2B", "Pencil 2B", "office_supplies", "pen", "แท่ง", 5, 20),
    ("ปากกามาร์คเกอร์", "Marker Pen", "office_supplies", "pen", "แท่ง", 15, 45),
    ("ปากกาไฮไลท์เตอร์", "Highlighter", "office_supplies", "pen", "แท่ง", 10, 30),
    ("ยางลบ", "Eraser", "office_supplies", "stationery", "ชิ้น", 5, 15),
    ("ไม้บรรทัดสแตนเลส", "Stainless Ruler", "office_supplies", "stationery", "ชิ้น", 15, 60),
    ("คัตเตอร์", "Cutter Knife", "office_supplies", "stationery", "ชิ้น", 20, 80),
    ("กรรไกร", "Scissors", "office_supplies", "stationery", "ชิ้น", 25, 120),
    ("คลิปหนีบกระดาษ", "Paper Clip", "office_supplies", "clip", "กล่อง", 25, 80),
    ("เย็บกระดาษเล็ก", "Small Stapler", "office_supplies", "stapler", "ชิ้น", 45, 150),
    ("เย็บกระดาษใหญ่", "Heavy Duty Stapler", "office_supplies", "stapler", "ชิ้น", 150, 450),
    ("ลวดเย็บกระดาษ", "Staple Wire", "office_supplies", "stapler", "กล่อง", 15, 50),
    ("แสตมป์รับเงิน", "Revenue Stamp", "office_supplies", "stamp", "ชิ้น", 80, 200),
    ("หมึกเต้าท์บุ๊ค", "Toner Cartridge", "office_supplies", "toner", "ชิ้น", 800, 3500),
    ("หมึกพิมพ์เลเซอร์", "Laser Toner", "office_supplies", "toner", "ชิ้น", 1200, 4500),
    ("หมึกพิมพ์อิงค์เจ็ท", "Inkjet Cartridge", "office_supplies", "ink", "ชิ้น", 350, 1500),
    ("โฟลเดอร์สีพลาสติก", "Plastic Folder", "office_supplies", "folder", "แผ่น", 3, 15),
    ("แฟ้มจัดเก็บเอกสาร", "Document Binder", "office_supplies", "folder", "แฟ้ม", 35, 120),
    ("ซองจดหมาย", "Envelope", "office_supplies", "envelope", "แพ็ค", 40, 120),
    ("สมุดโน้ต", "Notebook", "office_supplies", "notebook", "เล่ม", 25, 80),
    ("สมุดบัญชี", "Account Book", "office_supplies", "notebook", "เล่ม", 60, 180),
    ("กระดาษชำระเงิน", "Payment Voucher", "office_supplies", "form", "เล่ม", 30, 90),
    ("ใบเสร็จรับเงิน", "Receipt Book", "office_supplies", "form", "เล่ม", 35, 100),
    ("เทปกาวใส", "Clear Tape", "office_supplies", "tape", "ม้วน", 25, 65),
    ("เทปกาวสองหน้า", "Double-Sided Tape", "office_supplies", "tape", "ม้วน", 30, 80),

    # --- Electronics & IT (ELC) ---
    ("สายไฟ VCTF", "VCTF Power Cable", "electronics", "cable", "เมตร", 18, 90),
    ("สายไฟ THW", "THW Wire", "electronics", "cable", "เมตร", 15, 70),
    ("สาย LAN CAT6", "LAN Cable CAT6", "electronics", "network", "เมตร", 30, 80),
    ("สาย LAN CAT6A", "LAN Cable CAT6A", "electronics", "network", "เมตร", 40, 100),
    ("สาย HDMI", "HDMI Cable", "electronics", "cable", "เส้น", 80, 300),
    ("สาย USB-C", "USB-C Cable", "electronics", "cable", "เส้น", 60, 250),
    ("หลอดไฟ LED", "LED Bulb", "electronics", "lighting", "ชิ้น", 60, 180),
    ("โคมไฟดาวน์ไลท์ LED", "LED Downlight", "electronics", "lighting", "ชิ้น", 120, 350),
    ("หลอดไฟฟลูออเรสเซนต์", "Fluorescent Tube", "electronics", "lighting", "ชิ้น", 50, 150),
    ("โคมไฟฉุกเฉิน", "Emergency Light", "electronics", "lighting", "ชิ้น", 350, 900),
    ("เบรกเกอร์ไฟฟ้า", "Circuit Breaker", "electronics", "electrical", "ชิ้น", 80, 450),
    ("เต้ารับไฟฟ้า", "Power Outlet", "electronics", "electrical", "ชิ้น", 35, 120),
    ("สวิตช์ไฟฟ้า", "Electrical Switch", "electronics", "electrical", "ชิ้น", 25, 90),
    ("แบตเตอรี่สำรอง UPS", "UPS Battery Backup", "electronics", "power", "เครื่อง", 3200, 8500),
    ("อะแดปเตอร์ไฟ", "Power Adapter", "electronics", "power", "ชิ้น", 120, 500),
    ("เครื่องชาร์จแบต", "Battery Charger", "electronics", "power", "เครื่อง", 250, 800),
    ("เราเตอร์ WiFi", "WiFi Router", "electronics", "networking", "เครื่อง", 800, 4000),
    ("สวิตช์เครือข่าย", "Network Switch", "electronics", "networking", "เครื่อง", 600, 3500),
    ("Access Point", "Wireless Access Point", "electronics", "networking", "เครื่อง", 1200, 5000),
    ("Patch Panel", "Patch Panel", "electronics", "networking", "ชิ้น", 500, 1800),
    ("กล่องเครือข่าย", "Network Cabinet", "electronics", "networking", "ตู้", 2500, 12000),
    ("เมาส์ไร้สาย", "Wireless Mouse", "electronics", "peripheral", "ชิ้น", 250, 800),
    ("คีย์บอร์ด USB", "USB Keyboard", "electronics", "peripheral", "ชิ้น", 200, 600),
    ("จอมอนิเตอร์", "Monitor Display", "electronics", "peripheral", "ชิ้น", 3200, 8500),
    ("เว็บแคม", "Webcam", "electronics", "peripheral", "ชิ้น", 450, 2500),
    ("หูฟัง", "Headset", "electronics", "peripheral", "ชิ้น", 200, 1500),
    ("ลำโพง", "Speaker", "electronics", "peripheral", "ชิ้น", 150, 1200),
    ("กล้องวงจรปิด IP", "IP Camera", "electronics", "surveillance", "ตัว", 1800, 6500),
    ("กล้องวงจรปิด Dome", "Dome Camera", "electronics", "surveillance", "ตัว", 1200, 4500),
    ("เครื่องบันทึก NVR", "NVR Recorder", "electronics", "surveillance", "เครื่อง", 4500, 15000),

    # --- Furniture & Equipment (FRN) ---
    ("โต๊ะทำงาน", "Office Desk", "furniture", "desk", "ตัว", 1500, 6500),
    ("เก้าอี้ออฟฟิศ", "Office Chair", "furniture", "chair", "ตัว", 800, 4500),
    ("เก้าอี้ประชุม", "Conference Chair", "furniture", "chair", "ตัว", 500, 2500),
    ("ตู้เก็บเอกสาร", "Filing Cabinet", "furniture", "cabinet", "ตัว", 1200, 5000),
    ("ตู้เซฟ", "Safe Box", "furniture", "cabinet", "ตัว", 2500, 15000),
    ("ชั้นวางของ", "Storage Shelf", "furniture", "shelf", "ตัว", 600, 3000),
    ("โต๊ะประชุม", "Conference Table", "furniture", "desk", "ตัว", 4500, 25000),
    ("เคาน์เตอร์ต้อนรับ", "Reception Counter", "furniture", "desk", "ตัว", 8000, 35000),
    ("กั้นออฟฟิศ", "Office Partition", "furniture", "partition", "แผ่น", 800, 3500),
    ("Whiteboard", "Whiteboard", "furniture", "board", "แผ่น", 350, 1800),
    ("ตู้เย็นดื่มน้ำ", "Water Dispenser", "furniture", "appliance", "เครื่อง", 3500, 9500),
    ("เครื่องทำน้ำอุ่น", "Water Heater", "furniture", "appliance", "เครื่อง", 1200, 5500),
    ("เครื่องปรับอากาศ", "Air Conditioner", "furniture", "appliance", "เครื่อง", 12000, 45000),
    ("พัดลมไฟฟ้า", "Electric Fan", "furniture", "appliance", "เครื่อง", 450, 1800),
    ("เครื่องทำลายเอกสาร", "Paper Shredder", "furniture", "equipment", "เครื่อง", 1500, 6500),
    ("เครื่องพิมพ์", "Printer", "furniture", "equipment", "เครื่อง", 2500, 15000),
    ("เครื่องสแกน", "Document Scanner", "furniture", "equipment", "เครื่อง", 3500, 18000),
    ("เครื่องฉีกบัตร", "Time Attendance Machine", "furniture", "equipment", "เครื่อง", 3500, 12000),
    ("เครื่องคิดเลข", "Calculator", "furniture", "equipment", "เครื่อง", 120, 450),
    ("เครื่องซีลพลาสติก", "Plastic Sealer", "furniture", "equipment", "เครื่อง", 650, 2500),

    # --- Safety Equipment (SAF) ---
    ("หมวกกันน็อค", "Safety Helmet", "safety_equipment", "ppe", "ใบ", 80, 350),
    ("ถุงมือกันไฟฟ้า", "Insulated Gloves", "safety_equipment", "ppe", "คู่", 45, 180),
    ("ถุงมือยาง", "Rubber Gloves", "safety_equipment", "ppe", "คู่", 15, 60),
    ("แว่นตานิรภัย", "Safety Goggles", "safety_equipment", "ppe", "อัน", 35, 150),
    ("หน้ากากป้องกันฝุ่น", "Dust Mask", "safety_equipment", "ppe", "ชิ้น", 8, 45),
    ("หน้ากาก N95", "N95 Respirator", "safety_equipment", "ppe", "ชิ้น", 15, 80),
    ("รองเท้าบู๊ทนิรภัย", "Safety Boots", "safety_equipment", "ppe", "คู่", 350, 1200),
    ("เข็มขัดนิรภัย", "Safety Harness", "safety_equipment", "ppe", "ชุด", 450, 1800),
    ("เสื้อสะท้อนแสง", "Reflective Vest", "safety_equipment", "ppe", "ตัว", 60, 200),
    ("แผ่นปฐมพยาบาล", "First Aid Kit", "safety_equipment", "medical", "ชุด", 350, 1500),
    ("ถังดับเพลิง", "Fire Extinguisher", "safety_equipment", "fire", "ถัง", 450, 1800),
    ("หัวฉีดน้ำดับเพลิง", "Fire Hose Nozzle", "safety_equipment", "fire", "ชิ้น", 250, 800),
    ("ป้ายเตือนภัย", "Warning Sign", "safety_equipment", "signage", "ชิ้น", 80, 350),
    ("กรวยจราจร", "Traffic Cone", "safety_equipment", "signage", "ชิ้น", 45, 180),
    ("แถบกันลื่น", "Anti-Slip Tape", "safety_equipment", "safety", "ม้วน", 80, 250),
    ("เครื่องตรวจก๊าซ", "Gas Detector", "safety_equipment", "detection", "เครื่อง", 2500, 8500),
    ("ไฟฉุกเฉิน", "Emergency Light", "safety_equipment", "emergency", "ชิ้น", 180, 600),
    ("เต็นท์กันฝน", "Rain Shelter Tent", "safety_equipment", "weather", "หลัง", 800, 3500),

    # --- Tools (TLS) ---
    ("สว่านไฟฟ้า", "Power Drill", "tools", "power_tool", "เครื่อง", 450, 2200),
    ("เครื่องตัดเหล็ก", "Angle Grinder", "tools", "power_tool", "เครื่อง", 550, 2500),
    ("ปืนยิงคราบ", "Nail Gun", "tools", "power_tool", "เครื่อง", 800, 3500),
    ("เครื่องเจียร", "Bench Grinder", "tools", "power_tool", "เครื่อง", 900, 3500),
    ("เครื่องบด", "Sander", "tools", "power_tool", "เครื่อง", 500, 2200),
    ("ปั๊มน้ำ", "Water Pump", "tools", "power_tool", "เครื่อง", 1200, 5500),
    ("เครื่องอัดอากาศ", "Air Compressor", "tools", "power_tool", "เครื่อง", 2500, 12000),
    ("เครื่องเชื่อมไฟฟ้า", "Arc Welder", "tools", "power_tool", "เครื่อง", 2000, 9500),
    ("คีมปากแบน", "Pliers", "tools", "hand_tool", "คู่", 45, 180),
    ("ปากกาหัวแหลม", "Long Nose Pliers", "tools", "hand_tool", "คู่", 45, 150),
    ("ไขควงพร้อมดอก", "Screwdriver Set", "tools", "hand_tool", "ชุด", 80, 450),
    ("รังน้ำมัน", "Adjustable Wrench", "tools", "hand_tool", "คู่", 60, 250),
    ("คีมตัด", "Bolt Cutter", "tools", "hand_tool", "คู่", 150, 650),
    ("ค้อนยาง", "Rubber Mallet", "tools", "hand_tool", "คู่", 60, 200),
    ("ระดับน้ำมัน", "Spirit Level", "tools", "hand_tool", "คู่", 80, 350),
    ("มีดคัตเตอร์อุตสาหกรรม", "Industrial Cutter", "tools", "hand_tool", "ชิ้น", 80, 300),
    ("เข็มขัดช่าง", "Tool Belt", "tools", "accessory", "ชุด", 150, 500),
    ("กล่องเครื่องมือ", "Tool Box", "tools", "accessory", "ใบ", 350, 1500),
    ("วัดระยะเลเซอร์", "Laser Distance Meter", "tools", "measurement", "เครื่อง", 800, 3500),
    ("เทปวัด", "Measuring Tape", "tools", "measurement", "คู่", 25, 120),

    # --- Cleaning Supplies (CLN) ---
    ("น้ำยาทำความสะอาดพื้น", "Floor Cleaner", "cleaning_supplies", "cleaner", "แกลลอน", 80, 250),
    ("น้ำยาล้างจาน", "Dishwashing Liquid", "cleaning_supplies", "cleaner", "ขวด", 35, 120),
    ("น้ำยาทำความสะอาดกระจก", "Glass Cleaner", "cleaning_supplies", "cleaner", "ขวด", 30, 90),
    ("น้ำยาซักผ้า", "Laundry Detergent", "cleaning_supplies", "detergent", "ถุง", 120, 450),
    ("น้ำยาปรับผ้านุ่ม", "Fabric Softener", "cleaning_supplies", "detergent", "ขวด", 60, 180),
    ("น้ำยาฆ่าเชื้อ", "Disinfectant", "cleaning_supplies", "sanitizer", "แกลลอน", 90, 280),
    ("แอลกอฮอล์เจล", "Hand Sanitizer", "cleaning_supplies", "sanitizer", "ขวด", 45, 150),
    ("ไม้กวาด", "Broom", "cleaning_supplies", "tool", "คู่", 35, 120),
    ("ไม้ถูพื้น", "Mop", "cleaning_supplies", "tool", "คู่", 60, 200),
    ("ผ้าขี้ริ้ว", "Cleaning Cloth", "cleaning_supplies", "tool", "ชุด", 40, 120),
    ("ถุงขยะดำ", "Garbage Bag", "cleaning_supplies", "waste", "แพ็ค", 60, 180),
    ("ถุงขยะใหญ่", "Large Garbage Bag", "cleaning_supplies", "waste", "แพ็ค", 80, 250),
    ("กระดาษทิชชู่", "Tissue Paper", "cleaning_supplies", "tissue", "แพ็ค", 50, 180),
    ("กระดาษเช็ดมือ", "Paper Towel", "cleaning_supplies", "tissue", "แพ็ค", 80, 250),
    ("น้ำยาขจัดคราบ", "Stain Remover", "cleaning_supplies", "cleaner", "ขวด", 45, 150),
    ("น้ำหอมปรับอากาศ", "Air Freshener", "cleaning_supplies", "freshener", "กระป๋อง", 50, 180),
    ("ก้อนส้ง", "Toilet Bowl Cleaner", "cleaning_supplies", "cleaner", "ก้อน", 25, 80),
    ("ถ่านฮีตา", "Dehumidifier Charcoal", "cleaning_supplies", "freshener", "กล่อง", 40, 120),

    # --- Food & Beverage (FNB) ---
    ("กาแฟ 3 in 1", "Instant Coffee 3-in-1", "food_beverage", "beverage", "แพ็ค", 120, 350),
    ("ชาเขียว", "Green Tea", "food_beverage", "beverage", "แพ็ค", 80, 250),
    ("น้ำตาลกระป๋อง", "Cane Sugar", "food_beverage", "pantry", "ถุง", 35, 90),
    ("ครีมเทียม", "Non-Dairy Creamer", "food_beverage", "pantry", "ขวด", 45, 120),
    ("นมข้นหวาน", "Sweetened Condensed Milk", "food_beverage", "pantry", "กระป๋อง", 25, 60),
    ("บะหมี่กึ่งสำเร็จรูป", "Instant Noodles", "food_beverage", "snack", "แพ็ค", 40, 120),
    ("ขนมปัง", "Bread", "food_beverage", "bakery", "แพ็ค", 35, 80),
    ("น้ำดื่ม", "Drinking Water", "food_beverage", "beverage", "แพ็ค", 60, 200),
    ("น้ำอัดลม", "Carbonated Drink", "food_beverage", "beverage", "แพ็ค", 120, 350),
    ("ขนุนกระป๋อง", "Canned Fruit", "food_beverage", "canned", "กระป๋อง", 25, 60),
    ("ปลากระป๋อง", "Canned Fish", "food_beverage", "canned", "กระป๋อง", 20, 50),
    ("น้ำผลไม้", "Fruit Juice", "food_beverage", "beverage", "กล่อง", 15, 45),
    ("บิสกิต", "Biscuits", "food_beverage", "snack", "แพ็ค", 25, 80),
    ("ข้าวสาร", "Rice", "food_beverage", "staple", "ถุง", 300, 650),
    ("น้ำมันพืช", "Vegetable Oil", "food_beverage", "pantry", "ขวด", 55, 120),
]

# Brand pool per category for variety
_BRANDS: Dict[str, List[str]] = {
    "building_materials": ["SCG", "CPAC", "SIAM", "INSEE", "JAYJAY", "Diamond", "Cap Coppertech"],
    "office_supplies": ["3M", "Pentel", "Pilot", "Faber-Castell", "Double A", "PaperOne", "KOKUYO"],
    "electronics": ["Legrand", "Schneider", "Panasonic", "TP-Link", "Cisco", "Hikvision", "APC"],
    "furniture": ["IKEA", "Index", "SB Furniture", "Oriental", "Zenith", "Perfect"],
    "safety_equipment": ["3M", "MSA", "Honeywell", "Uvex", "Ansell", "Dräger"],
    "tools": ["Bosch", "Makita", "Stanley", "DeWalt", "Milwaukee", "Hilti"],
    "cleaning_supplies": ["Unilever", "Colgate", "Dettol", "Pif Paf", "Sara Lee", "Lion"],
    "food_beverage": ["Nescafe", "Lipton", "Oishi", "Boontham", "Doi Kham", "NatureGift"],
}

# Category prefix codes for SKU generation
_CAT_PREFIX: Dict[str, str] = {
    "building_materials": "BLD",
    "office_supplies": "OFF",
    "electronics": "ELC",
    "furniture": "FRN",
    "safety_equipment": "SAF",
    "tools": "TLS",
    "cleaning_supplies": "CLN",
    "food_beverage": "FNB",
}

# Size/spec variants to create multiple SKUs from base products
_SIZE_VARIANTS = [
    ("เกรด A", "Grade A"),
    ("เกรด B", "Grade B"),
    ("ขนาดเล็ก", "Small Size"),
    ("ขนาดกลาง", "Medium Size"),
    ("ขนาดใหญ่", "Large Size"),
    ("แบบมาตรฐาน", "Standard Type"),
    ("แบบพรีเมียม", "Premium Type"),
    ("รุ่นใหม่", "New Model"),
]


def generate_skus(count: int = 1200, seed: int = 42) -> List[SKU]:
    """
    Generate `count` unique SKUs from the base product catalogue.

    Expands the ~165 base products with brand + spec variants to reach the target count.
    """
    rng = random.Random(seed)
    skus: List[SKU] = []
    seen_codes: set = set()

    # Track per-category sequence numbers
    cat_seq: Dict[str, int] = {cat: 1 for cat in _CAT_PREFIX}

    # Phase 1: One SKU per base product (no variant)
    for name_th, name_en, category, subcat, unit, price_lo, price_hi in _BASE_PRODUCTS:
        sku = _make_sku(rng, name_th, name_en, category, subcat, unit, price_lo, price_hi, cat_seq)
        if sku.sku_code not in seen_codes:
            skus.append(sku)
            seen_codes.add(sku.sku_code)

    logger.info("Phase 1: %d base SKUs generated", len(skus))

    # Phase 2: Add brand variants until we reach `count`
    idx = 0
    while len(skus) < count:
        name_th, name_en, category, subcat, unit, price_lo, price_hi = _BASE_PRODUCTS[idx % len(_BASE_PRODUCTS)]
        brands = _BRANDS.get(category, ["Generic"])
        spec_th, spec_en = rng.choice(_SIZE_VARIANTS)

        brand = rng.choice(brands)
        full_name_th = f"{name_th} {brand} {spec_th}"
        full_name_en = f"{name_en} {brand} {spec_en}"

        sku = _make_sku(
            rng, full_name_th, full_name_en, category, subcat, unit,
            price_lo, price_hi, cat_seq, brand=brand, spec=spec_en,
        )
        if sku.sku_code not in seen_codes:
            skus.append(sku)
            seen_codes.add(sku.sku_code)
        idx += 1

    logger.info("Phase 2: %d total SKUs generated (target: %d)", len(skus), count)
    return skus[:count]


def _make_sku(
    rng: random.Random,
    name_th: str, name_en: str, category: str, subcategory: str,
    unit: str, price_lo: float, price_hi: float,
    cat_seq: Dict[str, int],
    brand: str = None,
    spec: str = None,
) -> SKU:
    """Create a single SKU with auto-incrementing category-based code."""
    prefix = _CAT_PREFIX.get(category, "GEN")
    seq = cat_seq.get(category, 1)
    cat_seq[category] = seq + 1
    sku_code = f"{prefix}-{subcategory[:3].upper()}-{seq:04d}"

    price = round(rng.uniform(price_lo, price_hi), 2)

    return SKU(
        sku_code=sku_code,
        name_th=name_th,
        name_en=name_en,
        category=category,
        subcategory=subcategory,
        unit=unit,
        unit_price=price,
        brand=brand,
        spec=spec,
    )


def main():
    parser = argparse.ArgumentParser(description="Seed SKU reference database")
    parser.add_argument("--count", type=int, default=1200, help="Number of SKUs to generate")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility")
    parser.add_argument("--json-only", action="store_true", help="Skip DB, export JSON only")
    parser.add_argument("--output", type=str, default=None, help="Custom JSON output path")
    parser.add_argument("--db-url", type=str, default=None, help="PostgreSQL connection string")
    parser.add_argument("--supabase-url", type=str, default=None)
    parser.add_argument("--supabase-key", type=str, default=None)
    parser.add_argument("--create-schema", action="store_true", help="Create DB schema before seeding")
    args = parser.parse_args()

    # 1. Generate SKUs
    logger.info("Generating %d SKUs (seed=%d)...", args.count, args.seed)
    skus = generate_skus(count=args.count, seed=args.seed)

    # 2. Validate via Pydantic (already done during construction, but verify batch)
    batch = SKUBatch(skus=skus, source="synthetic_v1")
    logger.info(
        "Validated: %d SKUs across %d categories",
        len(batch.skus),
        len(set(s.category for s in batch.skus)),
    )

    # Category breakdown
    cat_counts: Dict[str, int] = {}
    for s in skus:
        cat_counts[s.category] = cat_counts.get(s.category, 0) + 1
    for cat, cnt in sorted(cat_counts.items()):
        logger.info("  %-20s %4d SKUs", cat, cnt)

    # 3. Always export JSON
    output_path = Path(args.output) if args.output else OUTPUT_DIR / f"sku_master_{args.count}_seed{args.seed}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "source": "synthetic_v1",
        "seed": args.seed,
        "count": len(skus),
        "category_counts": cat_counts,
        "generated_at": batch.generated_at.isoformat(),
        "skus": [s.model_dump() for s in skus],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    logger.info("Exported %d SKUs to %s", len(skus), output_path)

    # 4. Seed DB if not json-only
    if not args.json_only:
        from ml_tools.matching.sku_repository import SKURepository

        repo = SKURepository(
            connection_string=args.db_url,
            supabase_url=args.supabase_url,
            supabase_key=args.supabase_key,
        )

        if args.create_schema and repo.mode == "psycopg2":
            logger.info("Creating schema...")
            repo.create_schema()

        if repo.mode == "offline":
            logger.warning("No DB connection — JSON export only. Set DATABASE_URL or SUPABASE_URL to seed DB.")
        else:
            logger.info("Seeding %d SKUs to DB (mode=%s)...", len(skus), repo.mode)
            written = repo.bulk_upsert(skus)
            logger.info("Seeded %d/%d SKUs successfully", written, len(skus))
            repo.close()

    logger.info("Done. %d SKUs ready.", len(skus))


if __name__ == "__main__":
    main()
