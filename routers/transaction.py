from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from typing import List, Optional
from datetime import datetime
from database import get_db
from models import Transaction, Fertilizer, TransactionType
from schemas import TransactionCreate, TransactionUpdate, TransactionResponse
from auth import get_current_active_user
from models import User


router = APIRouter(prefix="/api/transactions", tags=["Transactions"])


@router.post("", response_model=TransactionResponse, status_code=201)
def create_transaction(
    transaction: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    # Verify fertilizer exists
    fertilizer = db.query(Fertilizer).filter(Fertilizer.id == transaction.fertilizer_id).first()
    if not fertilizer:
        raise HTTPException(status_code=404, detail="Fertilizer not found")
    
    # Validate stock for export
    if transaction.type == TransactionType.EXPORT:
        if fertilizer.quantity_in_stock < transaction.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient stock. Available: {fertilizer.quantity_in_stock} {fertilizer.unit}"
            )
    
    # Calculate total amount
    total_amount = transaction.quantity * transaction.unit_price
    
    # Create transaction
    db_transaction = Transaction(
        **transaction.dict(),
        total_amount=total_amount,
        user_id=current_user.id,
    )
    db.add(db_transaction)
    
    # Update fertilizer stock
    if transaction.type == TransactionType.IMPORT:
        fertilizer.quantity_in_stock += transaction.quantity
    else:
        fertilizer.quantity_in_stock -= transaction.quantity
    
    db.commit()
    db.refresh(db_transaction)
    db.refresh(fertilizer)
    
    # Build response with related data
    return TransactionResponse(
        **db_transaction.__dict__,
        fertilizer_name=fertilizer.name,
        fertilizer_code=fertilizer.code,
        user_name=current_user.full_name or current_user.username
    )


@router.get("", response_model=List[TransactionResponse])
def list_transactions(
    skip: int = 0,
    limit: int = 100,
    fertilizer_id: Optional[int] = None,
    type: Optional[TransactionType] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    query = db.query(Transaction).join(Fertilizer).join(User)
    
    if fertilizer_id:
        query = query.filter(Transaction.fertilizer_id == fertilizer_id)
    if type:
        query = query.filter(Transaction.type == type)
    if start_date:
        query = query.filter(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.filter(Transaction.transaction_date <= end_date)
    
    transactions = query.order_by(Transaction.transaction_date.desc()).offset(skip).limit(limit).all()
    
    return [
        TransactionResponse(
            **t.__dict__,
            fertilizer_name=t.fertilizer.name,
            fertilizer_code=t.fertilizer.code,
            user_name=t.user.full_name or t.user.username
        )
        for t in transactions
    ]


@router.get("/summary")
def get_transaction_summary(
    fertilizer_id: Optional[int] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    query = db.query(Transaction)
    
    if fertilizer_id:
        query = query.filter(Transaction.fertilizer_id == fertilizer_id)
    if start_date:
        query = query.filter(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.filter(Transaction.transaction_date <= end_date)
    
    import_total = query.filter(Transaction.type == TransactionType.IMPORT).with_entities(
        func.coalesce(func.sum(Transaction.quantity), 0),
        func.coalesce(func.sum(Transaction.total_amount), 0)
    ).first()
    
    export_total = query.filter(Transaction.type == TransactionType.EXPORT).with_entities(
        func.coalesce(func.sum(Transaction.quantity), 0),
        func.coalesce(func.sum(Transaction.total_amount), 0)
    ).first()
    
    return {
        "import": {
            "quantity": float(import_total[0] or 0),
            "amount": float(import_total[1] or 0)
        },
        "export": {
            "quantity": float(export_total[0] or 0),
            "amount": float(export_total[1] or 0)
        }
    }


@router.get("/{transaction_id}", response_model=TransactionResponse)
def get_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    transaction = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    
    return TransactionResponse(
        **transaction.__dict__,
        fertilizer_name=transaction.fertilizer.name,
        fertilizer_code=transaction.fertilizer.code,
        user_name=transaction.user.full_name or transaction.user.username
    )


@router.put("/{transaction_id}", response_model=TransactionResponse)
def update_transaction(
    transaction_id: int,
    transaction_update: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    transaction = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    
    fertilizer = transaction.fertilizer
    update_data = transaction_update.dict(exclude_unset=True)
    
    # Handle quantity change - need to adjust stock
    if "quantity" in update_data and update_data["quantity"] != transaction.quantity:
        old_qty = transaction.quantity
        new_qty = update_data["quantity"]
        diff = new_qty - old_qty
        
        if transaction.type == TransactionType.EXPORT:
            if fertilizer.quantity_in_stock < diff:
                raise HTTPException(status_code=400, detail="Insufficient stock for this change")
            fertilizer.quantity_in_stock -= diff
        else:
            fertilizer.quantity_in_stock += diff
    
    # Handle unit_price change
    if "unit_price" in update_data:
        transaction.unit_price = update_data["unit_price"]
    
    if "quantity" in update_data:
        transaction.quantity = update_data["quantity"]
    
    if "note" in update_data:
        transaction.note = update_data["note"]
    
    # Recalculate total
    transaction.total_amount = transaction.quantity * transaction.unit_price
    
    db.commit()
    db.refresh(transaction)
    db.refresh(fertilizer)
    
    return TransactionResponse(
        **transaction.__dict__,
        fertilizer_name=fertilizer.name,
        fertilizer_code=fertilizer.code,
        user_name=transaction.user.full_name or transaction.user.username
    )


@router.delete("/{transaction_id}")
def delete_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user)
):
    transaction = db.query(Transaction).filter(Transaction.id == transaction_id).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    
    fertilizer = transaction.fertilizer
    
    # Reverse stock change
    if transaction.type == TransactionType.IMPORT:
        if fertilizer.quantity_in_stock < transaction.quantity:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete: would result in negative stock"
            )
        fertilizer.quantity_in_stock -= transaction.quantity
    else:
        fertilizer.quantity_in_stock += transaction.quantity
    
    db.delete(transaction)
    db.commit()
    db.refresh(fertilizer)
    
    return {"message": "Transaction deleted successfully"}
