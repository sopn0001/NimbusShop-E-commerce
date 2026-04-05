from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import text
from db import get_db
from models import OrderIn, OrderOut
from servicebus import publish_order_created
from auth import get_current_user

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderOut, status_code=201)
def create_order(
    payload: OrderIn,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    total = round(sum(i.unit_price * i.quantity for i in payload.items), 2)

    order_row = db.execute(text("""
        INSERT INTO Orders (customer_name, customer_email, total_amount, status)
        OUTPUT INSERTED.order_id, INSERTED.customer_name, INSERTED.customer_email,
               INSERTED.total_amount, INSERTED.status, INSERTED.created_at
        VALUES (:customer_name, :customer_email, :total_amount, 'pending')
    """), {
        "customer_name":  payload.customer_name,
        "customer_email": payload.customer_email,
        "total_amount":   total,
    }).mappings().first()

    order_id = order_row["order_id"]
    items_out = []

    for item in payload.items:
        item_row = db.execute(text("""
            INSERT INTO OrderItems (order_id, product_id, product_name, quantity, unit_price)
            OUTPUT INSERTED.order_item_id, INSERTED.order_id, INSERTED.product_id,
                   INSERTED.product_name, INSERTED.quantity, INSERTED.unit_price
            VALUES (:order_id, :product_id, :product_name, :quantity, :unit_price)
        """), {
            "order_id":     order_id,
            "product_id":   item.product_id,
            "product_name": item.product_name,
            "quantity":     item.quantity,
            "unit_price":   item.unit_price,
        }).mappings().first()
        items_out.append(dict(item_row))

    db.commit()

    order_out = {**dict(order_row), "items": items_out}

    # Publish event to Azure Service Bus for downstream services
    # (Payment Service, Shipping Service). Fire-and-forget — a Service Bus
    # failure will NOT roll back the order.
    publish_order_created(order_out)

    return order_out


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: int, db: Session = Depends(get_db)):
    order_row = db.execute(text("""
        SELECT order_id, customer_name, customer_email, total_amount, status, created_at
        FROM Orders WHERE order_id = :oid
    """), {"oid": order_id}).mappings().first()

    if not order_row:
        raise HTTPException(status_code=404, detail="Order not found")

    items = db.execute(text("""
        SELECT order_item_id, order_id, product_id, product_name, quantity, unit_price
        FROM OrderItems WHERE order_id = :oid
    """), {"oid": order_id}).mappings().all()

    return {**dict(order_row), "items": [dict(i) for i in items]}
