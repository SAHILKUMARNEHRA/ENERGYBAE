"""
Pydantic schemas for structured electricity bill data extraction.
"""

from typing import Optional, List
from pydantic import BaseModel, Field
from datetime import date


class MonthlyConsumption(BaseModel):
    """Single month's electricity consumption data."""
    month: Optional[str] = Field(default=None, description="Month and year, e.g. 'February 2025', 'January 2026'")
    units_consumed: Optional[int] = Field(default=None, description="Total units (kWh) consumed in that billing month")
    bill_amount: Optional[float] = Field(default=None, description="Bill amount in INR for that month")


class BillData(BaseModel):
    """Structured data extracted from an MSEDCL electricity bill."""
    consumer_name: Optional[str] = Field(default=None, description="Full name of the consumer as printed on the bill")
    consumer_number: Optional[str] = Field(default=None, description="12-digit consumer number, e.g. '439322232375'")
    sanctioned_load_kw: Optional[float] = Field(default=None, description="Sanctioned load in kW, e.g. 3.30 or 1.0")
    connection_type: Optional[str] = Field(default=None, description="Connection type code, e.g. '90LT I Res 1-Phase'")
    billing_month: Optional[str] = Field(default=None, description="Primary billing month/period on the bill, e.g. 'January 2026'")
    units_consumed: Optional[int] = Field(default=None, description="Units consumed in the primary billing period. Use 0 if not found.")
    bill_amount: Optional[float] = Field(default=None, description="Total bill amount in INR")
    fixed_charges: Optional[float] = Field(default=None, description="Fixed charges component in INR")
    meter_number: Optional[str] = Field(default=None, description="Meter number/ID")
    due_date: Optional[str] = Field(default=None, description="Payment due date")
    solar_panel_capacity_w: Optional[int] = Field(default=None, description="Existing solar panel capacity in Watts, if any")
    monthly_history: Optional[List[MonthlyConsumption]] = Field(
        default=None,
        description="Historical monthly consumption data if visible on the bill (up to 12 months)"
    )
    confidence_score: Optional[float] = Field(
        default=0.8,
        description="Confidence score (0.0-1.0) of the extraction accuracy"
    )


class ExtractionResult(BaseModel):
    """Result wrapper for the extraction pipeline."""
    success: bool
    data: Optional[BillData] = None
    error: Optional[str] = None
    raw_text: Optional[str] = None
    extraction_method: str = Field(default="unknown", description="Method used: 'pdf', 'vision', 'ocr'")


class UploadResponse(BaseModel):
    """API response for bill upload."""
    success: bool
    message: str
    status: Optional[str] = None
    job_id: Optional[str] = None
    extracted_data: Optional[dict] = None
    excel_filename: Optional[str] = None
    confidence_score: Optional[float] = None
    extraction_method: Optional[str] = None
    sheet_url: Optional[str] = None
