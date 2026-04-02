from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime


class OrderItemIn(BaseModel):
    product_id:   int
    product_name: str
    quantity:     int   = Field(gt=0)
    unit_price:   float = Field(gt=0)


class OrderIn(BaseModel):
    customer_name:  str = Field(min_length=1, max_length=200)
    customer_email: str = Field(min_length=1, max_length=200)
    items: List[OrderItemIn] = Field(min_length=1)


class OrderItemOut(BaseModel):
    order_item_id: int
    order_id:      int
    product_id:    int
    product_name:  str
    quantity:      int
    unit_price:    float


class OrderOut(BaseModel):
    order_id:       int
    customer_name:  str
    customer_email: str
    total_amount:   float
    status:         str
    created_at:     datetime
    items:          List[OrderItemOut]
