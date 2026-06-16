"""
Thai-localised data providers built on top of Faker.

Produces realistic company names, addresses, tax IDs, product names, and
person names for procurement documents.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import List, Tuple

from faker import Faker


# ---------------------------------------------------------------------------
# Seed data – curated Thai procurement vocabulary
# ---------------------------------------------------------------------------

_THAI_COMPANY_PREFIXES = [
    "บริษัท", "ห้างหุ้นส่วนจำกัด", "บจก.", "หจก.",
]

_THAI_COMPANY_SUFFIXES = [
    "จำกัด", "จำกัด (มหาชน)",
]

_THAI_COMPANY_CORES = [
    "ไทยคอมเมิร์ซ",
    "เอ็มเอสเอส ซัพพลาย",
    "สมาร์ท เทคโนโลยี",
    "อินโนเวททีฟ เอ็นจิเนียริ่ง",
    "กรีน พลัส ทราดดิ้ง",
    "เอเชีย แอสเซท",
    "ฟิวเจอร์ ออโตเมชั่น",
    "เมกา อิเล็คทรอนิกส์",
    "ซันไรส์ ดิสทริบิวชั่น",
    "บลูโอเชียน โลจิสติกส์",
    "เอ็นเนอร์ยี่ โซลูชั่นส์",
    "เวิลด์ ไวด์ ออฟฟิศ",
    "เทเค อีควิปเมนท์",
    "พรีมิยั่ม ออดิโอ",
    "ดีลักซ์ แพคเกจจิ้ง",
    "เมโทร อินดัสเตรียล",
    "โกลด์เด้น ไรซ์",
    "โอเปร่า มีเดีย",
    "ไฮเทค เซอร์วิส",
    "อควา พลัส",
    "ยูนิเวอร์แซล เอ็นเตอร์ไพรส์",
    "พรีเซนต์ เพอร์เฟค",
    "รอยัล ซิสเต็มส์",
    "เอ็กเซลเลนท์ เอ็นเนอร์ยี่",
    "ซิกเนเจอร์ คอนซัลติ้ง",
    "เอ็ม แอนด์ เอ็น ซิสเต็มส์",
    "เอ็นเนอร์ยี่ พลัส",
    "ดีเอชแอล เทรดดิ้ง",
    "ออกซิเจน มาร์เก็ตติ้ง",
    "ซิลเวอร์ เวฟ ซัพพลาย",
]

_THAI_PRODUCT_NAMES = [
    ("กระดาษถ่ายเอกสาร A4 80gsm", "รีม", 80, 150),
    ("หมึกพิมพ์เลเซอร์ HP 85A", "ชิ้น", 1200, 2200),
    ("ปากกาลูกลื่น 0.5mm สีน้ำเงิน", "แท่ง", 8, 25),
    ("ดินสอ 2B ปากกา", "แท่ง", 5, 20),
    ("โฟลเดอร์สีพลาสติก A4", "แผ่น", 3, 15),
    ("สมุดโน้ตบุ๊ค B5 80 แผ่น", "เล่ม", 25, 60),
    ("แสตมป์รับเงิน 2x1 นิ้ว", "ชิ้น", 80, 200),
    ("หมึกเต้าท์บุ๊ค HP", "ขวด", 150, 350),
    ("สายไฟ VCTF 3.5 ตร.มม.", "เมตร", 45, 90),
    ("หลอดไฟ LED 9W", "ชิ้น", 60, 180),
    ("แอร์ขนาด 12000 BTU", "เครื่อง", 12000, 22000),
    ("เมาส์ไร้สาย Logitech", "ชิ้น", 350, 800),
    ("คีย์บอร์ด USB", "ชิ้น", 250, 600),
    ("จอมอนิเตอร์ 24 นิ้ว", "ชิ้น", 3200, 5500),
    ("สาย LAN CAT6 3 เมตร", "เส้น", 80, 200),
    ("เครื่องพิมพ์อิงค์เจ็ท", "เครื่อง", 3500, 8000),
    ("โต๊ะทำงานไม้อัด", "ตัว", 1500, 4500),
    ("เก้าอี้ออฟฟิศนวมแผ่น", "ตัว", 800, 2500),
    ("ตู้เซฟ 15 นิ้ว", "ตัว", 2500, 6000),
    ("เครื่องทำลายเอกสาร", "เครื่อง", 1800, 5500),
    ("แผ่นเอกสารปึกสปริงบองค์", "ชุด", 120, 350),
    ("เครื่องฉีกบัตรพนักงาน", "เครื่อง", 4500, 9000),
    ("แบตเตอรี่สำรอง UPS 1KVA", "เครื่อง", 3200, 7500),
    ("กล้องวงจรปิด IP Camera", "ตัว", 1800, 4500),
    ("เราเตอร์ WiFi 6", "เครื่อง", 1500, 4000),
    ("สวิตช์เครือข่าย 24 พอร์ต", "เครื่อง", 1200, 3500),
    ("ไม้บรรทัดสแตนเลส 30cm", "ชิ้น", 15, 45),
    ("เครื่องคิดเลข Casio", "เครื่อง", 180, 450),
    ("แฟ้มจัดเก็บเอกสาร", "แฟ้ม", 35, 120),
    ("ป้ายชื่อบริษัทอะคริลิค", "ชิ้น", 250, 800),
    ("เครื่องซีลพลาสติก", "เครื่อง", 850, 2000),
    ("ตู้เย็นดื่มน้ำ", "เครื่อง", 4500, 9500),
    ("เครื่องทำน้ำอุ่น", "เครื่อง", 2200, 5500),
    ("โคมไฟดาวน์ไลท์ LED", "ชิ้น", 120, 350),
    ("สายไฟพ่นสี 1.5 ตร.มม.", "เมตร", 18, 35),
    ("เทปกาวใส 2 นิ้ว", "ม้วน", 25, 65),
    ("ซองจดหมายขนาด DL", "แพ็ค", 40, 120),
    ("ป้ายเตือนกีดขวาง", "ชิ้น", 80, 250),
    ("อุปกรณ์เครือข่าย Patch Panel", "ชิ้น", 500, 1500),
    ("แผ่นไม้อัดระแนง", "แผ่น", 180, 450),
]

_THAI_DISTRICTS = [
    "เขตวัฒนา กรุงเทพมหานคร 10110",
    "เขตบางรัก กรุงเทพมหานคร 10500",
    "เขตลาดกระบัง กรุงเทพมหานคร 10520",
    "เขตห้วยขวาง กรุงเทพมหานคร 10310",
    "เขตดินแดง กรุงเทพมหานคร 10400",
    "เขตบางนา กรุงเทพมหานคร 10260",
    "เขตสวนหลวง กรุงเทพมหานคร 10250",
    "เขตดุสิต กรุงเทพมหานคร 10300",
    "เขตจตุจักร กรุงเทพมหานคร 10900",
    "เขตพระโขนง กรุงเทพมหานคร 10110",
    "เขตสาทร กรุงเทพมหานคร 10120",
    "เขตปทุมวัน กรุงเทพมหานคร 10330",
    "เมืองนนทบุรี นนทบุรี 11000",
    "เมืองปากเกร็ด นนทบุรี 11120",
    "เมืองสมุทรปราการ สมุทรปราการ 10270",
    "เมืองปทุมธานี ปทุมธานี 12000",
    "เมืองนครปฐม นครปฐม 73000",
    "เมืองชลบุรี ชลบุรี 20000",
    "เมืองเชียงใหม่ เชียงใหม่ 50000",
    "เมืองภูเก็ต ภูเก็ต 83000",
]

_THAI_POSITIONS = [
    "กรรมการผู้จัดการ",
    "ผู้จัดการฝ่ายการเงิน",
    "ผู้จัดการฝ่ายจัดซื้อ",
    "ผู้จัดการทั่วไป",
    "หัวหน้าฝ่ายบัญชี",
    "ผู้อำนวยการ",
    "รองกรรมการผู้จัดการ",
    "เจ้าหน้าที่บริหาร",
]

_THAI_DOC_TYPES = [
    "ใบกำกับภาษี",
    "ใบเสร็จรับเงิน",
    "ใบส่งของ",
    "ใบวางบิล",
    "ใบสั่งซื้อ",
]


# ---------------------------------------------------------------------------
# Provider class
# ---------------------------------------------------------------------------

@dataclass
class ThaiDataProvider:
    """Generate procurement content using Faker + curated seed data."""

    seed: int = 42
    faker: Faker = field(init=False)

    def __post_init__(self):
        self.faker = Faker("th_TH")
        self.faker.seed_instance(self.seed)

    # -- company ---------------------------------------------------

    def company_name(self) -> str:
        prefix = random.Random(self.faker.random_int()).choice(_THAI_COMPANY_PREFIXES)
        core = random.Random(self.faker.random_int()).choice(_THAI_COMPANY_CORES)
        suffix = random.Random(self.faker.random_int()).choice(_THAI_COMPANY_SUFFIXES)
        return f"{prefix} {core} {suffix}"

    def address(self) -> str:
        """Return a Thai street + district address."""
        num = self.faker.random_int(1, 999)
        street = random.Random(self.faker.random_int()).choice(
            ["ถนนสุขุมวิท", "ถนนเพชรบุรี", "ถนนรัชดาภิเษก",
             "ถนนพหลโยธิน", "ถนนลาดพร้าว", "ถนนศรีนครินทร์",
             "ถนนวิภาวดีรังสิต", "ถนนเพลินจิต", "ถนนสีลม",
             "ถนนบางนา-ตราด", "ถนนรามคำแหง", "ถนนอุดมสุข"]
        )
        soi = f"ซอย{self.faker.random_int(1, 80)}"
        district = random.Random(self.faker.random_int()).choice(_THAI_DISTRICTS)
        return f"{num} {street} {soi} {district}"

    # -- tax id ----------------------------------------------------

    def tax_id(self) -> str:
        """Generate a 13-digit Thai tax ID (checksum-valid)."""
        digits = [self.faker.random_int(0, 9) for _ in range(12)]
        # Luhn-like Thai tax-ID checksum
        weights = [13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2]
        total = sum(d * w for d, w in zip(digits, weights))
        check = (11 - (total % 11)) % 10
        return "".join(str(d) for d in digits) + str(check)

    # -- phone -----------------------------------------------------

    def phone(self) -> str:
        prefixes = ["02", "038", "053", "074", "02"]
        p = random.Random(self.faker.random_int()).choice(prefixes)
        rest = self.faker.numerify("###-####")
        return f"{p}-{rest}"

    # -- products --------------------------------------------------

    def line_items(self, count: int = None) -> List[Tuple[str, str, str, float, float, float]]:
        """Return *count* tuples: (sku, name, unit, quantity, unit_price, total)."""
        if count is None:
            count = random.Random(self.faker.random_int()).randint(3, 12)

        chosen = random.Random(self.faker.random_int()).sample(
            range(len(_THAI_PRODUCT_NAMES)),
            min(count, len(_THAI_PRODUCT_NAMES)),
        )
        # Allow duplicates up to count
        while len(chosen) < count:
            chosen.append(random.Random(self.faker.random_int()).randint(0, len(_THAI_PRODUCT_NAMES) - 1))

        items = []
        for idx in chosen:
            name, unit, price_lo, price_hi = _THAI_PRODUCT_NAMES[idx]
            qty = self.faker.random_int(1, 50)
            unit_price = round(
                random.Random(self.faker.random_int()).uniform(price_lo, price_hi), 2
            )
            total = round(qty * unit_price, 2)
            sku = f"SKU-{self.faker.random_int(1000, 99999):05d}"
            items.append((sku, name, unit, float(qty), unit_price, total))
        return items

    # -- dates / numbers ------------------------------------------

    def doc_number(self, prefix: str = "TAX") -> str:
        year = self.faker.random_int(2567, 2568)
        seq = self.faker.random_int(1, 99999)
        return f"{prefix}{year}{seq:05d}"

    def doc_type(self) -> str:
        return random.Random(self.faker.random_int()).choice(_THAI_DOC_TYPES)

    def signatory(self) -> Tuple[str, str]:
        name = self.faker.name()
        pos = random.Random(self.faker.random_int()).choice(_THAI_POSITIONS)
        return name, pos
