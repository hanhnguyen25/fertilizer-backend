from sqlalchemy import Column, Integer, String, Float, DateTime, Enum, ForeignKey, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from database import Base
import enum


class TransactionType(str, enum.Enum):
    IMPORT = "import"      # Nhập kho
    EXPORT = "export"      # Xuất kho (bán)


class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(100))
    is_active = Column(Integer, default=1)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    transactions = relationship("Transaction", back_populates="user")


class Fertilizer(Base):
    __tablename__ = "fertilizers"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False, index=True)
    code = Column(String(50), unique=True, index=True)  # Mã phân bón
    description = Column(Text)
    unit = Column(String(20), default="kg")  # Đơn vị: kg, tấn, bao, lít
    price_import = Column(Float, default=0)  # Giá nhập
    price_export = Column(Float, default=0)  # Giá bán
    quantity_in_stock = Column(Float, default=0)  # Tồn kho hiện tại
    min_stock_alert = Column(Float, default=0)  # Cảnh báo tồn kho tối thiểu
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    transactions = relationship("Transaction", back_populates="fertilizer")


class Transaction(Base):
    __tablename__ = "transactions"
    
    id = Column(Integer, primary_key=True, index=True)
    fertilizer_id = Column(Integer, ForeignKey("fertilizers.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type = Column(Enum(TransactionType), nullable=False)
    quantity = Column(Float, nullable=False)  # Số lượng
    unit_price = Column(Float, nullable=False)  # Đơn giá
    total_amount = Column(Float, nullable=False)  # Thành tiền
    note = Column(Text)
    transaction_date = Column(DateTime(timezone=True), server_default=func.now())
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    fertilizer = relationship("Fertilizer", back_populates="transactions")
    user = relationship("User", back_populates="transactions")