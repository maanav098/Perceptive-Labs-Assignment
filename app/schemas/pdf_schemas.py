from typing import Literal, Optional
from pydantic import BaseModel, Field
 
 
class Party(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    gstin: Optional[str] = Field(None, description="15-char GSTIN, uppercase, no spaces")
    pan: Optional[str] = Field(None, description="10-char PAN; chars 3-12 of GSTIN if not printed")
    state: Optional[str] = None
    state_code: Optional[str] = Field(None, description="2-digit code, e.g. '24'")
 
 
class LineItem(BaseModel):
    serial_no: Optional[int] = None
    description: Optional[str] = Field(None, description="Goods only; never tax/cess/TCS rows")
    hsn_code: Optional[str] = None
    quantity: Optional[float] = None
    unit: Optional[str] = Field(None, description="e.g. MT, MTS, KGS")
    rate: Optional[float] = Field(None, description="Price per unit, plain number")
    amount: Optional[float] = Field(None, description="Taxable amount of this line (qty x rate)")
 
 
class TaxSummary(BaseModel):
    taxable_value: Optional[float] = None
    cgst_rate: Optional[float] = Field(None, description="Percent, e.g. 9.0 for 9%")
    cgst_amount: Optional[float] = None
    sgst_rate: Optional[float] = Field(None, description="Percent")
    sgst_amount: Optional[float] = None
    igst_rate: Optional[float] = Field(None, description="Percent")
    igst_amount: Optional[float] = None
    cess_rate: Optional[str] = Field(None, description="As printed, e.g. '400/MT' or '0%'")
    cess_amount: Optional[float] = None
    tcs_rate: Optional[float] = Field(None, description="Percent")
    tcs_amount: Optional[float] = None
    total_gst: Optional[float] = Field(None, description="cgst + sgst + igst only (no cess, no TCS)")
    round_off: Optional[float] = None
 
 
class InvoiceData(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = Field(None, description="ISO format YYYY-MM-DD")
    order_number: Optional[str] = None
    order_date: Optional[str] = Field(None, description="ISO format YYYY-MM-DD")
    payment_terms: Optional[str] = None
    vehicle_number: Optional[str] = Field(None, description="Indian format like GJ03BZ6663, no spaces")
    eway_bill_number: Optional[str] = None
    irn: Optional[str] = None
    seller: Party = Field(default_factory=Party)
    billed_to: Party = Field(default_factory=Party)
    shipped_to: Party = Field(default_factory=Party)
    line_items: list[LineItem] = Field(default_factory=list)
    tax: TaxSummary = Field(default_factory=TaxSummary)
    total_amount: Optional[float] = Field(None, description="Final grand total payable")
    amount_in_words: Optional[str] = None
 
 
class ExtractionResponse(BaseModel):
    method: Literal["direct", "llm"]
    filename: str
    text_source: Optional[Literal["text_layer", "ocr", "llm_native"]] = None
    data: InvoiceData
    warnings: list[str] = Field(default_factory=list)
    processing_time_ms: Optional[int] = None