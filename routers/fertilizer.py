from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from typing import List, Optional
from database import get_db
from models import Fertilizer, Transaction, TransactionType
from schemas import (
    FertilizerCreate, FertilizerUpdate, FertilizerResponse,
    FertilizerStockResponse, StockReport, DashboardStats
)
from auth import get_current_active_user
from models import User


router = APIRouter(prefix="/api/fertilizers", tags=["Fertilizers"])


@router.post("", response_model=FertilizerResponse, status_code=201)
def create_fertilizer(
    fertilizer: FertilizerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    # Check code uniqueness
    if fertilizer.code and db.query(Fertilizer).filter(Fertilizer.code == fertilizer.code).first():
        raise HTTPException(status_code=400, detail="Fertilizer code already exists")
    
    db_fertilizer = Fertilizer(**fertilizer.dict())
    db.add(db_fertilizer)
    db.commit()
    db.refresh(db_fertilizer)
    return db_fertilizer


@router.get("", response_model=List[FertilizerResponse])
def list_fertilizers(
    skip: int = 0,
    limit: int = 100,
    search: Optional[str] = None,
    low_stock_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    query = db.query(Fertilizer)
    
    if search:
        query = query.filter(
            or_(
                Fertilizer.name.ilike(f"%{search}%"),
                Fertilizer.code.ilike(f"%{search}%")
            )
        )
    
    if low_stock_only:
        query = query.filter(Fertilizer.quantity_in_stock <= Fertilizer.min_stock_alert)
    
    return query.offset(skip).limit(limit).all()


@router.get("/dashboard", response_model=DashboardStats)
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    from datetime import datetime, timedelta
    
    total_fertilizers = db.query(Fertilizer).count()
    low_stock_count = db.query(Fertilizer).filter(
        Fertilizer.quantity_in_stock <= Fertilizer.min_stock_alert
    ).count()
    
    # This month stats
    start_of_month = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    
    total_import = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
        Transaction.type == TransactionType.IMPORT,
        Transaction.transaction_date >= start_of_month
    ).scalar()
    
    total_export = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
        Transaction.type == TransactionType.EXPORT,
        Transaction.transaction_date >= start_of_month
    ).scalar()
    
    total_stock_value = db.query(func.coalesce(func.sum(
        Fertilizer.quantity_in_stock * Fertilizer.price_import
    ), 0)).scalar()
    
    return DashboardStats(
        total_fertilizers=total_fertilizers,
        low_stock_count=low_stock_count,
        total_import_this_month=float(total_import or 0),
        total_export_this_month=float(total_export or 0),
        total_stock_value=float(total_stock_value or 0)
    )


@router.get("/stock-report", response_model=List[StockReport])
def get_stock_report(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    fertilizers = db.query(Fertilizer).all()
    reports = []
    
    for f in fertilizers:
        total_imported = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
            Transaction.fertilizer_id == f.id,
            Transaction.type == TransactionType.IMPORT
        ).scalar()
        
        total_exported = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
            Transaction.fertilizer_id == f.id,
            Transaction.type == TransactionType.EXPORT
        ).scalar()
        
        stock_value = f.quantity_in_stock * f.price_import
        
        reports.append(StockReport(
            fertilizer_id=f.id,
            fertilizer_name=f.name,
            fertilizer_code=f.code,
            unit=f.unit,
            current_stock=f.quantity_in_stock,
            min_stock_alert=f.min_stock_alert,
            total_imported=float(total_imported or 0),
            total_exported=float(total_exported or 0),
            stock_value=stock_value,
            is_low_stock=f.quantity_in_stock <= f.min_stock_alert
        ))
    
    return reports


@router.get("/{fertilizer_id}", response_model=FertilizerStockResponse)
def get_fertilizer(
    fertilizer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    fertilizer = db.query(Fertilizer).filter(Fertilizer.id == fertilizer_id).first()
    if not fertilizer:
        raise HTTPException(status_code=404, detail="Fertilizer not found")
    
    total_imported = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
        Transaction.fertilizer_id == fertilizer_id,
        Transaction.type == TransactionType.IMPORT
    ).scalar()
    
    total_exported = db.query(func.coalesce(func.sum(Transaction.quantity), 0)).filter(
        Transaction.fertilizer_id == fertilizer_id,
        Transaction.type == TransactionType.EXPORT
    ).scalar()
    
    return FertilizerStockResponse(
        **fertilizer.__dict__,
        total_imported=float(total_imported or 0),
        total_exported=float(total_exported or 0),
        stock_value=fertilizer.quantity_in_stock * fertilizer.price_import
    )


@router.put("/{fertilizer_id}", response_model=FertilizerResponse)
def update_fertilizer(
    fertilizer_id: int,
    fertilizer_update: FertilizerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    fertilizer = db.query(Fertilizer).filter(Fertilizer.id == fertilizer_id).first()
    if not fertilizer:
        raise HTTPException(status_code=404, detail="Fertilizer not found")
    
    update_data = fertilizer_update.dict(exclude_unset=True)
    
    # Check code uniqueness
    if "code" in update_data and update_data["code"]:
        existing = db.query(Fertilizer).filter(
            Fertilizer.code == update_data["code"],
            Fertilizer.id != fertilizer_id
        ).first()
        if existing:
            raise HTTPException(status_code=400, detail="Fertilizer code already exists")
    
    for field, value in update_data.items():
        setattr(fertilizer, field, value)
    
    db.commit()
    db.refresh(fertilizer)
    return fertilizer


@router.delete("/{fertilizer_id}")
def delete_fertilizer(
    fertilizer_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    fertilizer = db.query(Fertilizer).filter(Fertilizer.id == fertilizer_id).first()
    if not fertilizer:
        raise HTTPException(status_code=404, detail="Fertilizer not found")
    
    # Check if has transactions
    has_transactions = db.query(Transaction).filter(
        Transaction.fertilizer_id == fertilizer_id
    ).first()
    if has_transactions:
        raise HTTPException(
            status_code=400, 
            detail="Cannot delete fertilizer with existing transactions"
        )
    
    db.delete(fertilizer)
    db.commit()
    return {"message": "Fertilizer deleted successfully"}
