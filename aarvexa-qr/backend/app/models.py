from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, UniqueConstraint, Index
from sqlalchemy.orm import relationship
from .database import Base

def now():
    return datetime.now(timezone.utc)

class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(Integer, primary_key=True)
    name = Column(String(160), nullable=False)
    slug = Column(String(80), unique=True, nullable=False, index=True)
    logo_url = Column(String(500), default="")
    description = Column(Text, default="")
    address = Column(String(300), default="")
    phone = Column(String(40), default="")
    currency = Column(String(8), default="INR")
    tax_rate = Column(Float, default=5.0)  # percent
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=now)

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(200), unique=True, nullable=False, index=True)
    password_hash = Column(String(500), nullable=False)
    role = Column(String(30), nullable=False)  # admin | reception | kitchen
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=now)

class RestaurantTable(Base):
    __tablename__ = "restaurant_tables"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    label = Column(String(40), nullable=False)
    qr_token = Column(String(80), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("restaurant_id", "label"),)

class Category(Base):
    __tablename__ = "menu_categories"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    sort_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)

class MenuItem(Base):
    __tablename__ = "menu_items"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("menu_categories.id"), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    description = Column(Text, default="")
    price = Column(Float, nullable=False)
    image_url = Column(String(600), default="")
    is_veg = Column(Boolean, default=True)
    is_available = Column(Boolean, default=True)
    customizations = Column(Text, default="")  # comma separated options
    created_at = Column(DateTime(timezone=True), default=now)

class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False, index=True)
    table_id = Column(Integer, ForeignKey("restaurant_tables.id"), nullable=False, index=True)
    order_number = Column(String(40), unique=True, nullable=False, index=True)
    client_order_id = Column(String(80), unique=True, nullable=False, index=True)
    customer_name = Column(String(120), default="")
    status = Column(String(30), default="new", index=True)
    special_instructions = Column(Text, default="")
    subtotal = Column(Float, default=0)
    tax_amount = Column(Float, default=0)
    total = Column(Float, default=0)
    cancel_reason = Column(Text, default="")
    source = Column(String(30), default="qr")
    created_at = Column(DateTime(timezone=True), default=now, index=True)
    updated_at = Column(DateTime(timezone=True), default=now, onupdate=now)
    items = relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")
    table = relationship("RestaurantTable")

class OrderItem(Base):
    __tablename__ = "order_items"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    menu_item_id = Column(Integer, ForeignKey("menu_items.id"), nullable=True)
    name_snapshot = Column(String(160), nullable=False)
    price_snapshot = Column(Float, nullable=False)
    quantity = Column(Integer, nullable=False)
    customization = Column(String(300), default="")
    notes = Column(Text, default="")
    kitchen_status = Column(String(30), default="pending")  # pending|forwarded|preparing|ready
    forwarded_at = Column(DateTime(timezone=True), nullable=True)
    order = relationship("Order", back_populates="items")

class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    old_status = Column(String(30), default="")
    new_status = Column(String(30), nullable=False)
    changed_by = Column(String(200), default="system")
    note = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=now)

class KitchenForward(Base):
    __tablename__ = "kitchen_forwards"
    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey("orders.id"), nullable=False, index=True)
    order_item_id = Column(Integer, ForeignKey("order_items.id"), unique=True, nullable=False)
    forwarded_by = Column(String(200), default="")
    created_at = Column(DateTime(timezone=True), default=now)

class SessionRecord(Base):
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    jti = Column(String(80), unique=True, nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=now)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    restaurant_id = Column(Integer, nullable=True, index=True)
    actor = Column(String(200), default="")
    action = Column(String(120), nullable=False)
    detail = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=now)
