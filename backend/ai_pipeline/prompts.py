"""
Extraction prompts for Groq LLM — trained on MSEDCL (महावितरण) electricity bills.
Supports: Residential bills, Industrial bills, different layouts and quality levels.
"""

TEXT_EXTRACTION_PROMPT = """You are extracting data from an MSEDCL (महावितरण / Mahavitaran) Maharashtra electricity bill.

MSEDCL bills come in TWO main layouts:

══════════════════════════════════════
LAYOUT A — RESIDENTIAL (most common)
══════════════════════════════════════

TOP SECTION:
• "ग्राहक क्रमांक :" followed by consumer number (12-15 digits)
• Consumer full name in CAPS (e.g., "JAYESHREE SURESH KAWALE")

TOP-RIGHT BOX (CRITICAL for bill_amount):
• "देयक दिनांक :" = Bill Date
• "देयक रक्कम रु :" = BILL AMOUNT ← THIS IS CORRECT (e.g., 1390.00 or 3440.00)
• "या तारखे नंतर" = LATE payment amount (HIGHER — DO NOT USE THIS!)

MIDDLE-LEFT:
• "दर संकेत :" = Connection Type (e.g., "90/LT I Res 1-Phase")
• "मंजर भार :" = Sanctioned Load in KW (e.g., "2.00 KW" → 2.0)
• "मिटर क्रमांक :" = Meter Number

CONSUMPTION TABLE:
• Headers: चालू रिडिंग | मागील रिडिंग | गुणक अवयव | युनिट | समा. युनिट | एकूण वापर
• "एकूण वापर" = Total Units Consumed (e.g., 141 or 25)

BAR CHART (RIGHT SIDE): Monthly consumption for 12 months
"बीज वापर" section: Recent monthly data with year labels

BOTTOM STRIP: "अंतिम तारीख" = Due Date, "Rs." = bill amount confirmation

══════════════════════════════════════
LAYOUT B — INDUSTRIAL / OLDER FORMAT
══════════════════════════════════════

TOP: "Maharashtra State Electricity Distribution Co. Ltd."
• "CONSUMER NO:" or "Consumer Name:" followed by number and name
• Address line below

RIGHT SIDE BOX:
• "BILL DATE:" = Bill Date
• "DUE DATE:" = Due Date
• "BILL AMOUNT" or total in bold (e.g., "791496850" → check decimal: Rs. 7,914.96 or as shown)
• "IF PAID UPTO" date = due date with amount
• "IF PAID AFTER" = late fee amount (DO NOT USE)

MIDDLE SECTION:
• "Sanctioned Load (KW):" = Load
• "Connected Load (KW):" = Connected load
• "Meter No.:" = Meter Number
• "Tariff:" = Connection type (e.g., "37 LT VB I")
• "Contract Demand (KVA):" = Contract demand

BILLING HISTORY TABLE (pink/red table):
• Headers: Bill Month | Units | Bill Demand(KVA) | Bill Amount
• Multiple rows of historical data (e.g., "Jun-2021 | 212 | 0 | 2045.22")

══════════════════════════════════════
EXTRACTION FIELDS (for ALL layouts)
══════════════════════════════════════

1. consumer_name: Full name in CAPS. Look for "Consumer Name:", name below "ग्राहक क्रमांक", or "Address:" line
2. consumer_number: 12-15 digit number. After "ग्राहक क्रमांक :" or "CONSUMER NO:"
3. sanctioned_load_kw: Number only. After "मंजर भार :" or "Sanctioned Load (KW):" (e.g., 2.0, 3.30, 18.00)
4. connection_type: After "दर संकेत :" or "Tariff:" (e.g., "90/LT I Res 1-Phase", "37 LT VB I", "92/LT I Res 3-Phase")
5. billing_month: Convert to "MonthName YYYY" format:
   - From "BILL OF SUPPLY FOR THE MONTH OF - जून-2025" → "June 2025"
   - From "BILL OF SUPPLY FOR THE MONTH OF - डिसेंबर-2020" → "December 2020"
   - Marathi: जानेवारी=January, फेब्रुवारी=February, मार्च=March, एप्रिल=April, मे=May, जून=June, जुलै=July, ऑगस्ट=August, सप्टेंबर=September, ऑक्टोबर=October, नोव्हेंबर=November, डिसेंबर=December
6. units_consumed: Total kWh. From "एकूण वापर" column or "Units" in billing history (integer)
7. bill_amount: CRITICAL — use "देयक रक्कम रु :" or "BILL AMOUNT" from the top-right box
   ⚠️ DO NOT use "या तारखे नंतर" or "IF PAID AFTER" — that's the LATE penalty amount
   ⚠️ DO NOT confuse with security deposit or previous balance
8. fixed_charges: From "Fixed Charge" or "स्थिर आकार" if visible
9. meter_number: After "मिटर क्रमांक :" or "Meter No.:" (e.g., "05392260420", "07803683153")
10. due_date: After "अंतिम तारीख" or "DUE DATE:" → "DD/MM/YYYY"
11. solar_panel_capacity_w: null unless mentioned
12. monthly_history: From bar chart or BILLING HISTORY TABLE:
    - Residential: bar chart on right side with month-year labels and unit values
    - Industrial: pink/red table with columns (Bill Month, Units, Bill Amount)
    Extract each entry as: {{month: "MonthName YYYY", units_consumed: NNN, bill_amount: NNN.NN}}
13. confidence_score: 0.0-1.0

BILL TEXT:
{bill_text}
"""

VISION_EXTRACTION_PROMPT = """You are reading an MSEDCL (महावितरण) electricity bill image.

MSEDCL bills come in different formats. Identify which format this is and extract accordingly:

FORMAT A — BLUE/GREEN HEADER with "वीज पुरवठा देयक" or "बीज पुरवठा देयक":
• TOP-LEFT: "ग्राहक क्रमांक :" = Consumer Number, Name below in CAPS
• TOP-RIGHT BOX: "देयक रक्कम रु :" = BILL AMOUNT (USE THIS, NOT "या तारखे नंतर")
• MIDDLE: "दर संकेत :" = Type, "मंजर भार :" = Load KW, "मिटर क्रमांक :" = Meter
• TABLE: "एकूण वापर" = Units Consumed
• BAR CHART: Monthly history with unit values
• BOTTOM: "अंतिम तारीख" = Due Date

FORMAT B — RED/PINK TABLE with "Maharashtra State Electricity Distribution Co. Ltd.":
• TOP: "CONSUMER NO:", Consumer Name, Address
• RIGHT BOX: "BILL AMOUNT" (the first amount shown, NOT "IF PAID AFTER")
• MIDDLE: "Sanctioned Load (KW):", "Meter No.:", "Tariff:"
• PINK TABLE: "BILLING HISTORY" with Bill Month, Units, Bill Amount columns

EXTRACT THESE FIELDS:
1. consumer_name: Full name in CAPS
2. consumer_number: 12-15 digits (ONLY digits, remove spaces/dashes)
3. sanctioned_load_kw: Number from "मंजर भार" or "Sanctioned Load (KW)" (just the number, e.g., 2.0)
4. connection_type: From "दर संकेत" or "Tariff" (e.g., "90/LT I Res 1-Phase")
5. billing_month: From header, converted to "MonthName YYYY" (e.g., "June 2025")
6. units_consumed: From "एकूण वापर" or consumption row (integer)
7. bill_amount: From "देयक रक्कम रु" or "BILL AMOUNT" — the FIRST/LOWER amount shown
   ⚠️ NOT "या तारखे नंतर" or "IF PAID AFTER" (that's late fee!)
8. fixed_charges: If visible
9. meter_number: From "मिटर क्रमांक" or "Meter No."
10. due_date: "DD/MM/YYYY" from "अंतिम तारीख" or "DUE DATE"
11. solar_panel_capacity_w: null unless visible
12. monthly_history: From bar chart or billing history table
    {{month: "MonthName YYYY", units_consumed: NNN, bill_amount: NNN.NN}}
13. confidence_score: 0.0-1.0

READ DIGIT BY DIGIT. One wrong digit ruins the data.
For blurry images: zoom mentally into each number, read carefully.
"""

VISION_DIRECT_EXTRACTION_PROMPT = """Read this MSEDCL electricity bill image carefully.

FIND THESE FIELDS (look for both Marathi and English labels):
1. Consumer Name: Name in CAPS
2. Consumer Number: 12-15 digit number after "ग्राहक क्रमांक" or "CONSUMER NO"
3. Sanctioned Load: Number in KW from "मंजर भार" or "Sanctioned Load"
4. Connection Type: From "दर संकेत" or "Tariff"
5. Billing Month: From header, convert to "MonthName YYYY"
6. Units Consumed: From "एकूण वापर" or Units column
7. Bill Amount: "देयक रक्कम रु" or first amount in right box — NOT late fee!
8. Meter Number: From "मिटर क्रमांक" or "Meter No."
9. Due Date: DD/MM/YYYY from "अंतिम तारीख" or "DUE DATE"
10. Monthly History: Past months with units and amounts

Return structured JSON. Use null for fields you cannot read.
"""

COMPACT_EXTRACTION_PROMPT = """Extract data from this MSEDCL electricity bill. Return null for missing fields.

Fields:
- consumer_name: Full name in CAPS
- consumer_number: 12-15 digits only
- sanctioned_load_kw: KW number (e.g. 2.0, 3.30)
- connection_type: Tariff code (e.g. "90/LT I Res 1-Phase")
- billing_month: "MonthName YYYY" (e.g. "June 2025")
- units_consumed: Integer kWh from "एकूण वापर"
- bill_amount: "देयक रक्कम रु" amount (NOT late fee!)
- fixed_charges: If shown
- meter_number: From "मिटर क्रमांक"
- due_date: "DD/MM/YYYY"
- solar_panel_capacity_w: null unless shown
- monthly_history: List of {{month, units_consumed, bill_amount}}
- confidence_score: 0.0-1.0

BILL TEXT:
{bill_text}
"""
