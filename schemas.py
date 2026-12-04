from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from models import TransactionType


# User schemas
class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    full_name: Optional[str] = None


class UserCreate(UserBase):
    password: str = Field(..., min_length=6)


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    full_name: Optional[str] = None
    is_active: Optional[bool] = None


class UserResponse(UserBase):
    id: int
    is_active: bool
    created_at: datetime
    
    class Config:
        orm_mode = True


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    username: Optional[str] = None


# Fertilizer schemas
class FertilizerBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    code: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    unit: str = Field(default="kg", max_length=20)
    price_import: float = Field(default=0, ge=0)
    price_export: float = Field(default=0, ge=0)
    min_stock_alert: float = Field(default=0, ge=0)


class FertilizerCreate(FertilizerBase):
    pass


class FertilizerUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    code: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = None
    unit: Optional[str] = Field(None, max_length=20)
    price_import: Optional[float] = Field(None, ge=0)
    price_export: Optional[float] = Field(None, ge=0)
    min_stock_alert: Optional[float] = Field(None, ge=0)


class FertilizerResponse(FertilizerBase):
    id: int
    quantity_in_stock: float
    created_at: datetime
    updated_at: Optional[datetime]
    
    class Config:
        orm_mode = True


class FertilizerStockResponse(FertilizerResponse):
    """Extended response with stock info"""
    total_imported: float = 0
    total_exported: float = 0
    stock_value: float = 0  # Giá trị tồn kho


# Transaction schemas
class TransactionBase(BaseModel):
    fertilizer_id: int
    type: TransactionType
    quantity: float = Field(..., gt=0)
    unit_price: float = Field(..., ge=0)
    note: Optional[str] = None


class TransactionCreate(TransactionBase):
    pass


class TransactionUpdate(BaseModel):
    quantity: Optional[float] = Field(None, gt=0)
    unit_price: Optional[float] = Field(None, ge=0)
    note: Optional[str] = None


class TransactionResponse(TransactionBase):
    id: int
    total_amount: float
    transaction_date: datetime
    created_at: datetime
    fertilizer_name: Optional[str] = None
    fertilizer_code: Optional[str] = None
    user_name: Optional[str] = None
    
    class Config:
        orm_mode = True


# Report schemas
class StockReport(BaseModel):
    fertilizer_id: int
    fertilizer_name: str
    fertilizer_code: Optional[str]
    unit: str
    current_stock: float
    min_stock_alert: float
    total_imported: float
    total_exported: float
    stock_value: float
    is_low_stock: bool


class DashboardStats(BaseModel):
    total_fertilizers: int
    low_stock_count: int
    total_import_this_month: float
    total_export_this_month: float
    total_stock_value: float