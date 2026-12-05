import os
import json
import uuid
import base64
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Text, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session, relationship

from passlib.context import CryptContext
from jose import JWTError, jwt

# ==============================================================================
# CONFIGURACIÓN DE BASE DE DATOS (PERSISTENTE EN NUBE O LOCAL) Y SEGURIDAD
# ==============================================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOADS_DIR = os.path.join(STATIC_DIR, "uploads")
os.makedirs(UPLOADS_DIR, exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    if DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL and "+psycopg2" not in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    DB_PATH = os.path.join(BASE_DIR, "yayis.db")
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

SECRET_KEY = os.environ.get("SECRET_KEY", "carniceria_yayis_super_secret_key_2026_mx")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 14

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


# ==============================================================================
# MODELOS SQLALCHEMY (BASE DE DATOS RELACIONAL)
# ==============================================================================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, default="cajero")  # admin, cajero, repartidor
    hashed_password = Column(String, nullable=False)
    active = Column(Boolean, default=True)


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    contact = Column(String, default="")
    phone = Column(String, default="")
    notes = Column(String, default="")


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, index=True, nullable=False)  # Res, Cerdo, Pollo, Procesados, Abarrotes
    unit = Column(String, default="kg")  # kg, pza
    price_retail = Column(Float, nullable=False)
    price_wholesale = Column(Float, nullable=False)
    cost = Column(Float, default=0.0)
    stock = Column(Float, default=0.0)
    min_stock = Column(Float, default=5.0)
    image_url = Column(Text, default="")
    active = Column(Boolean, default=True)


class Client(Base):
    __tablename__ = "clients"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    alias = Column(String, default="")
    phone = Column(String, default="")
    address = Column(String, default="")
    birthday = Column(String, default="")  # YYYY-MM-DD
    credit_limit = Column(Float, default=0.0)
    debt = Column(Float, default=0.0)
    points = Column(Integer, default=0)
    notes = Column(String, default="")


class Sale(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True, nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    client_name = Column(String, default="Mostrador / Público General")
    payment_method = Column(String, default="efectivo")  # efectivo, transferencia, tarjeta, credito
    price_tier = Column(String, default="menudeo")  # menudeo, mayoreo
    subtotal = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    total = Column(Float, default=0.0)
    amount_received = Column(Float, default=0.0)
    change_given = Column(Float, default=0.0)
    is_delivery = Column(Boolean, default=False)
    cashier_name = Column(String, default="Caja")
    status = Column(String, default="completada")  # completada, cancelada
    cancel_reason = Column(String, default="")
    cancelled_by = Column(String, default="")
    cancelled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.now)

    items = relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan")


class SaleItem(Base):
    __tablename__ = "sale_items"
    id = Column(Integer, primary_key=True, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    product_name = Column(String, nullable=False)
    unit = Column(String, default="kg")
    qty = Column(Float, nullable=False)
    unit_price = Column(Float, nullable=False)
    subtotal = Column(Float, nullable=False)

    sale = relationship("Sale", back_populates="items")


class Delivery(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True, nullable=False)
    sale_folio = Column(String, default="")
    client_name = Column(String, nullable=False)
    phone = Column(String, default="")
    address = Column(String, nullable=False)
    reference = Column(String, default="")
    items_summary = Column(Text, default="")
    total = Column(Float, default=0.0)
    payment_status = Column(String, default="Pagado")  # Pagado, Cobrar al entregar
    driver_name = Column(String, default="Por asignar")
    status = Column(String, default="Pendiente")  # Pendiente, En Camino, Entregado
    created_at = Column(DateTime, default=datetime.now)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)


class Expense(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    concept = Column(String, nullable=False)
    category = Column(String, default="Operación")  # Insumos, Proveedores, Servicios, Nómina
    amount = Column(Float, nullable=False)
    user_name = Column(String, default="Admin")
    created_at = Column(DateTime, default=datetime.now)


class Merma(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    product_name = Column(String, nullable=False)
    qty = Column(Float, nullable=False)
    reason = Column(String, nullable=False)  # Hueso/Recorte, Caducidad, Temperatura, Otro
    cost_loss = Column(Float, default=0.0)
    user_name = Column(String, default="Admin")
    created_at = Column(DateTime, default=datetime.now)


class CashClosing(Base):
    __tablename__ = "cash_closings"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String, index=True, nullable=False)  # YYYY-MM-DD
    initial_fund = Column(Float, default=1500.0)
    total_cash_sales = Column(Float, default=0.0)
    total_transfer_sales = Column(Float, default=0.0)
    total_credit_sales = Column(Float, default=0.0)
    total_expenses = Column(Float, default=0.0)
    expected_cash = Column(Float, default=0.0)
    declared_cash = Column(Float, default=0.0)
    difference = Column(Float, default=0.0)
    closed_by = Column(String, default="Admin")
    closed_at = Column(DateTime, default=datetime.now)


class CashOpening(Base):
    __tablename__ = "cash_openings"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String, index=True, nullable=False)  # YYYY-MM-DD
    initial_fund = Column(Float, default=1500.0)
    notes = Column(String, default="")
    opened_by = Column(String, default="Caja")
    opened_at = Column(DateTime, default=datetime.now)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False)
    action = Column(String, nullable=False)
    details = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)


Base.metadata.create_all(bind=engine)


# Migración automática universal: garantiza que TODAS las columnas de TODAS las tablas existan
def auto_sync_all_columns():
    for table_name, table in Base.metadata.tables.items():
        for col in table.columns:
            if col.primary_key:
                continue
            if isinstance(col.type, Boolean):
                col_ddl = "BOOLEAN DEFAULT TRUE" if DATABASE_URL else "BOOLEAN DEFAULT 1"
            elif isinstance(col.type, Float):
                col_ddl = "DOUBLE PRECISION DEFAULT 0" if DATABASE_URL else "FLOAT DEFAULT 0"
            elif isinstance(col.type, Integer):
                col_ddl = "INTEGER"
            elif isinstance(col.type, DateTime):
                col_ddl = "TIMESTAMP" if DATABASE_URL else "DATETIME"
            elif isinstance(col.type, Text):
                col_ddl = "TEXT DEFAULT ''"
            else:
                col_ddl = "VARCHAR DEFAULT ''"

            sql = (
                f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col.name} {col_ddl}"
                if DATABASE_URL
                else f"ALTER TABLE {table_name} ADD COLUMN {col.name} {col_ddl}"
            )
            try:
                with engine.begin() as conn:
                    conn.execute(text(sql))
            except Exception:
                pass

    if DATABASE_URL:
        for extra_sql in [
            "ALTER TABLE products ALTER COLUMN image_url TYPE TEXT",
            "UPDATE products SET sku = 'SKU-' || id WHERE sku IS NULL OR sku = ''",
            "UPDATE products SET active = TRUE WHERE active IS NULL",
            "UPDATE users SET active = TRUE WHERE active IS NULL",
            "UPDATE sales SET status = 'completada' WHERE status IS NULL OR status = ''",
        ]:
            try:
                with engine.begin() as conn:
                    conn.execute(text(extra_sql))
            except Exception:
                pass


auto_sync_all_columns()


# ==============================================================================
# ESQUEMAS PYDANTIC (VALIDACIÓN DE ENTRADA/SALIDA)
# ==============================================================================
class ProductSchema(BaseModel):
    sku: str
    name: str
    category: str
    unit: str = "kg"
    price_retail: float
    price_wholesale: float
    cost: float = 0.0
    stock: float = 0.0
    min_stock: float = 5.0
    image_url: Optional[str] = ""


class StockAdjustSchema(BaseModel):
    delta: float
    reason: str = "Entrada de mercancía / Compra"


class MermaCreateSchema(BaseModel):
    product_id: int
    qty: float
    reason: str


class ClientSchema(BaseModel):
    name: str
    alias: Optional[str] = ""
    phone: Optional[str] = ""
    address: Optional[str] = ""
    birthday: Optional[str] = ""
    credit_limit: float = 0.0
    debt: float = 0.0
    points: int = 0
    notes: Optional[str] = ""


class DebtPaymentSchema(BaseModel):
    amount: float
    payment_method: str = "efectivo"


class SaleItemInput(BaseModel):
    product_id: int
    qty: float
    unit_price: float


class DeliveryInput(BaseModel):
    phone: Optional[str] = ""
    address: str
    reference: Optional[str] = ""
    driver_name: Optional[str] = "Por asignar"
    payment_status: Optional[str] = "Pagado"


class SaleCreateSchema(BaseModel):
    client_id: Optional[int] = None
    client_name: str = "Mostrador / Público General"
    payment_method: str = "efectivo"
    price_tier: str = "menudeo"
    discount: float = 0.0
    amount_received: float = 0.0
    is_delivery: bool = False
    delivery_info: Optional[DeliveryInput] = None
    items: List[SaleItemInput]


class SaleCancelSchema(BaseModel):
    reason: str = "Error de captura en producto o cantidad"


class DeliveryStatusSchema(BaseModel):
    status: str
    driver_name: Optional[str] = None
    payment_status: Optional[str] = None


class ExpenseCreateSchema(BaseModel):
    concept: str
    category: str = "Operación"
    amount: float
    created_at: Optional[str] = None


class CashCloseSchema(BaseModel):
    date_str: str
    initial_fund: float
    declared_cash: float


class CashOpenSchema(BaseModel):
    date_str: str
    initial_fund: float
    notes: Optional[str] = ""


class UserCreateSchema(BaseModel):
    username: str
    full_name: str
    role: str = "cajero"
    password: str


class UserUpdateSchema(BaseModel):
    full_name: str
    role: str
    password: Optional[str] = None
    active: bool = True


class SupplierCreateSchema(BaseModel):
    name: str
    contact: Optional[str] = ""
    phone: Optional[str] = ""
    notes: Optional[str] = ""


# ==============================================================================
# UTILIDADES DE SEGURIDAD Y DEPENDENCIAS
# ==============================================================================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión expirada o credenciales inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.active:
        raise credentials_exception
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: esta acción requiere permisos de Administrador / Dueño",
        )
    return current_user


def require_pos_or_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ("admin", "cajero"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: tu perfil de Repartidor no tiene acceso a este módulo",
        )
    return current_user


def log_audit(db: Session, username: str, action: str, details: str = ""):
    entry = AuditLog(username=username, action=action, details=details)
    db.add(entry)
    db.commit()


# ==============================================================================
# DATOS SEMILLA INICIALES (REALISTAS PARA MÉXICO)
# ==============================================================================
def seed_initial_data():
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            users = [
                User(username="admin", full_name="Administrador Yayis", role="admin", hashed_password=get_password_hash("yayis2026")),
                User(username="caja1", full_name="Cajero Mostrador 1", role="cajero", hashed_password=get_password_hash("caja2026")),
                User(username="reparto1", full_name="Carlos Repartidor", role="repartidor", hashed_password=get_password_hash("reparto2026")),
            ]
            db.add_all(users)
            db.commit()

        if db.query(Supplier).count() == 0:
            suppliers = [
                Supplier(name="Rastro TIF Municipal", contact="Ing. Roberto Méndez", phone="55-2341-8890", notes="Entrega canales res y cerdo martes y viernes"),
                Supplier(name="Avícola del Bajío", contact="Lic. Fernanda Ruiz", phone="55-8765-1120", notes="Pollo fresco diario 6:30 AM"),
                Supplier(name="Empacadora Suprema", contact="Carlos Peña", phone="55-9988-3344", notes="Embutidos, tocino y manteca"),
            ]
            db.add_all(suppliers)
            db.commit()

        if db.query(Product).count() == 0:
            products = [
                Product(sku="RES-001", name="Arrachera Marinada Premium", category="Res", unit="kg", price_retail=268.00, price_wholesale=245.00, cost=185.00, stock=28.5, min_stock=8.0, image_url="https://images.unsplash.com/photo-1603048297172-c92544798d5a?w=300&q=80"),
                Product(sku="RES-002", name="Bistec de Res Suave (Pulpa)", category="Res", unit="kg", price_retail=215.00, price_wholesale=198.00, cost=155.00, stock=42.0, min_stock=10.0, image_url="https://images.unsplash.com/photo-1588168333986-5078d3ae3976?w=300&q=80"),
                Product(sku="RES-003", name="Carne Molida Especial 90/10", category="Res", unit="kg", price_retail=189.00, price_wholesale=174.00, cost=135.00, stock=35.0, min_stock=10.0, image_url="https://images.unsplash.com/photo-1551028150-64b9f398f678?w=300&q=80"),
                Product(sku="RES-004", name="Costilla Cargada para Asar", category="Res", unit="kg", price_retail=195.00, price_wholesale=180.00, cost=140.00, stock=19.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1544025162-d76694265947?w=300&q=80"),
                Product(sku="RES-005", name="Diezmillo de Res sin Hueso", category="Res", unit="kg", price_retail=224.00, price_wholesale=206.00, cost=160.00, stock=24.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1607623814075-e51df1bdc82f?w=300&q=80"),
                Product(sku="RES-006", name="Chambarete con Hueso (Caldo)", category="Res", unit="kg", price_retail=148.00, price_wholesale=136.00, cost=102.00, stock=16.5, min_stock=5.0, image_url="https://images.unsplash.com/photo-1529692236671-f1f6cf9683ba?w=300&q=80"),
                Product(sku="CER-001", name="Chuleta Ahumada de Cerdo", category="Cerdo", unit="kg", price_retail=146.00, price_wholesale=134.00, cost=98.00, stock=30.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1602470520998-f4a52199a3d6?w=300&q=80"),
                Product(sku="CER-002", name="Costilla Baby Back Cerdo", category="Cerdo", unit="kg", price_retail=168.00, price_wholesale=154.00, cost=115.00, stock=18.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1544025162-d76694265947?w=300&q=80"),
                Product(sku="CER-003", name="Maciza de Cerdo Fresca", category="Cerdo", unit="kg", price_retail=134.00, price_wholesale=122.00, cost=90.00, stock=40.0, min_stock=12.0, image_url="https://images.unsplash.com/photo-1607623814075-e51df1bdc82f?w=300&q=80"),
                Product(sku="CER-004", name="Bistec de Cerdo / Lomo", category="Cerdo", unit="kg", price_retail=142.00, price_wholesale=130.00, cost=95.00, stock=25.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1602470520998-f4a52199a3d6?w=300&q=80"),
                Product(sku="POL-001", name="Pechuga de Pollo sin Hueso", category="Pollo", unit="kg", price_retail=138.00, price_wholesale=126.00, cost=92.00, stock=32.0, min_stock=10.0, image_url="https://images.unsplash.com/photo-1604503468506-a8da13d82791?w=300&q=80"),
                Product(sku="POL-002", name="Muslo y Pierna de Pollo", category="Pollo", unit="kg", price_retail=74.00, price_wholesale=66.00, cost=48.00, stock=45.0, min_stock=12.0, image_url="https://images.unsplash.com/photo-1587593810167-a84920ea0781?w=300&q=80"),
                Product(sku="POL-003", name="Alitas Adobadas Listas Asar", category="Pollo", unit="kg", price_retail=118.00, price_wholesale=108.00, cost=78.00, stock=14.0, min_stock=5.0, image_url="https://images.unsplash.com/photo-1567620832903-9fc6debc209f?w=300&q=80"),
                Product(sku="PRO-001", name="Chorizo Ranchero Casero Yayis", category="Procesados", unit="kg", price_retail=156.00, price_wholesale=142.00, cost=95.00, stock=22.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1585325701165-351af916e581?w=300&q=80"),
                Product(sku="PRO-002", name="Longaniza Roja Tradicional", category="Procesados", unit="kg", price_retail=148.00, price_wholesale=135.00, cost=90.00, stock=18.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1585325701165-351af916e581?w=300&q=80"),
                Product(sku="PRO-003", name="Carne al Pastor Preparada", category="Procesados", unit="kg", price_retail=162.00, price_wholesale=148.00, cost=105.00, stock=15.0, min_stock=5.0, image_url="https://images.unsplash.com/photo-1529692236671-f1f6cf9683ba?w=300&q=80"),
                Product(sku="PRO-004", name="Chicharrón Prensado", category="Procesados", unit="kg", price_retail=175.00, price_wholesale=160.00, cost=118.00, stock=9.5, min_stock=3.0, image_url="https://images.unsplash.com/photo-1607623814075-e51df1bdc82f?w=300&q=80"),
                Product(sku="ABA-001", name="Manteca de Cerdo Pura (1 Lt)", category="Abarrotes", unit="pza", price_retail=68.00, price_wholesale=60.00, cost=42.00, stock=25.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1589927986089-35812388d1f4?w=300&q=80"),
                Product(sku="ABA-002", name="Carbón Vegetal Mezquite 3kg", category="Abarrotes", unit="pza", price_retail=65.00, price_wholesale=56.00, cost=38.00, stock=30.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1529692236671-f1f6cf9683ba?w=300&q=80"),
                Product(sku="ABA-003", name="Salsa Macha Artesanal Frasco", category="Abarrotes", unit="pza", price_retail=55.00, price_wholesale=48.00, cost=30.00, stock=16.0, min_stock=4.0, image_url="https://images.unsplash.com/photo-1589927986089-35812388d1f4?w=300&q=80"),
            ]
            db.add_all(products)
            db.commit()

        if db.query(Client).count() == 0:
            today_md = datetime.now().strftime("%m-%d")
            clients = [
                Client(name="Taquería El Fogón (Don Beto)", alias="Don Beto", phone="55-4321-7788", address="Av. Hidalgo #142, Col. Centro", birthday="1980-05-14", credit_limit=5000.0, debt=1240.0, points=320, notes="Cliente mayoreo, compra diario 8 AM"),
                Client(name="Sra. Guadalupe Martínez", alias="Doña Lupita", phone="55-8899-2211", address="Calle Morelos #58, Col. Juárez", birthday=f"1975-{today_md}", credit_limit=1500.0, debt=0.0, points=185, notes="Prefiere cortes sin grasa"),
                Client(name="Restaurante La Hacienda", alias="La Hacienda", phone="55-7654-3210", address="Blvd. Reforma #890", birthday="1988-11-02", credit_limit=8000.0, debt=2650.0, points=540, notes="Pago los viernes por transferencia"),
                Client(name="Familia Hernández", alias="Los Hernández", phone="55-1122-3344", address="Privada Roble #12, Fracc. Las Palmas", birthday="1992-08-22", credit_limit=1000.0, debt=310.0, points=95, notes="Pide envío a domicilio los sábados"),
            ]
            db.add_all(clients)
            db.commit()

        if db.query(Delivery).count() == 0:
            d1 = Delivery(
                folio="ENV-1001",
                sale_folio="YAY-DEMO-01",
                client_name="Sra. Guadalupe Martínez",
                phone="55-8899-2211",
                address="Calle Morelos #58, Col. Juárez",
                reference="Portón blanco frente a la tienda de abarrotes",
                items_summary="1.5 kg Bistec de Res, 1 kg Pechuga sin Hueso",
                total=460.50,
                payment_status="Cobrar al entregar",
                driver_name="Carlos Repartidor",
                status="Pendiente",
            )
            db.add(d1)
            db.commit()
    finally:
        db.close()


seed_initial_data()

# ==============================================================================
# APLICACIÓN FASTAPI Y ENDPOINTS REST
# ==============================================================================
app = FastAPI(title="Carnicería Yayis - ERP & POS", version="3.3.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def serve_frontend():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


# --- AUTENTICACIÓN Y USUARIOS ---
@app.post("/api/auth/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Usuario o contraseña incorrectos")
    if not user.active:
        raise HTTPException(status_code=403, detail="Este usuario está desactivado")
    token = create_access_token(data={"sub": user.username, "role": user.role})
    log_audit(db, user.username, "LOGIN", f"Inicio de sesión exitoso ({user.role})")
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        },
    }


@app.get("/api/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role,
    }


@app.get("/api/users")
def list_users(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id.asc()).all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "full_name": u.full_name,
            "role": u.role,
            "active": u.active,
        }
        for u in users
    ]


@app.post("/api/users")
def create_user(payload: UserCreateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == payload.username.strip()).first():
        raise HTTPException(status_code=400, detail="El nombre de usuario ya existe")
    if payload.role not in ("admin", "cajero", "repartidor"):
        raise HTTPException(status_code=400, detail="Rol inválido")
    new_u = User(
        username=payload.username.strip(),
        full_name=payload.full_name.strip(),
        role=payload.role,
        hashed_password=get_password_hash(payload.password),
        active=True,
    )
    db.add(new_u)
    db.commit()
    db.refresh(new_u)
    log_audit(db, current_user.username, "CREAR_USUARIO", f"Usuario {new_u.username} ({new_u.role})")
    return {"id": new_u.id, "username": new_u.username, "full_name": new_u.full_name, "role": new_u.role, "active": new_u.active}


@app.put("/api/users/{user_id}")
def update_user(user_id: int, payload: UserUpdateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if payload.role not in ("admin", "cajero", "repartidor"):
        raise HTTPException(status_code=400, detail="Rol inválido")
    u.full_name = payload.full_name.strip()
    u.role = payload.role
    u.active = payload.active
    if payload.password and payload.password.strip():
        u.hashed_password = get_password_hash(payload.password.strip())
    db.commit()
    log_audit(db, current_user.username, "EDITAR_USUARIO", f"Actualizó usuario {u.username} -> rol {u.role}, activo={u.active}")
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "active": u.active}


# --- SUBIDA DE IMÁGENES PARA PRODUCTOS (PERSISTENTE EN BASE DE DATOS) ---
@app.post("/api/upload-image")
async def upload_product_image(file: UploadFile = File(...), current_user: User = Depends(require_admin)):
    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/jpg"}
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Solo se permiten imágenes JPG, PNG o WEBP")
    content = await file.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen no debe superar los 5 MB")

    encoded = base64.b64encode(content).decode("utf-8")
    data_uri = f"data:{file.content_type};base64,{encoded}"
    return {"image_url": data_uri}


# --- PRODUCTOS E INVENTARIO ---
@app.get("/api/products")
def list_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Product).filter(Product.active == True).order_by(Product.category, Product.name).all()


@app.post("/api/products")
def create_product(payload: ProductSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    existing = db.query(Product).filter(Product.sku == payload.sku.strip()).first()
    if existing:
        if not existing.active:
            for k, v in payload.model_dump().items():
                setattr(existing, k, v)
            existing.active = True
            db.commit()
            db.refresh(existing)
            return existing
        raise HTTPException(status_code=400, detail="Ya existe un producto con ese código SKU")
    prod = Product(**payload.model_dump())
    db.add(prod)
    db.commit()
    db.refresh(prod)
    log_audit(db, current_user.username, "CREAR_PRODUCTO", f"{prod.sku} - {prod.name} (${prod.price_retail})")
    return prod


@app.put("/api/products/{product_id}")
def update_product(product_id: int, payload: ProductSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    for k, v in payload.model_dump().items():
        setattr(prod, k, v)
    db.commit()
    db.refresh(prod)
    log_audit(db, current_user.username, "EDITAR_PRODUCTO", f"{prod.sku} - {prod.name}")
    return prod


@app.delete("/api/products/{product_id}")
def delete_product(product_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.active = False
    db.commit()
    log_audit(db, current_user.username, "ELIMINAR_PRODUCTO", f"{prod.sku} - {prod.name}")
    return {"ok": True}


@app.post("/api/products/{product_id}/adjust-stock")
def adjust_stock(product_id: int, payload: StockAdjustSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = round(max(0.0, (prod.stock or 0.0) + payload.delta), 3)
    db.commit()
    db.refresh(prod)
    log_audit(db, current_user.username, "AJUSTE_INVENTARIO", f"{prod.name}: {payload.delta:+.3f} {prod.unit} ({payload.reason})")
    return prod


# --- MERMAS Y PROVEEDORES ---
@app.get("/api/mermas")
def list_mermas(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Merma).order_by(Merma.created_at.desc()).limit(100).all()


@app.post("/api/mermas")
def register_merma(payload: MermaCreateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    if payload.qty <= 0:
        raise HTTPException(status_code=400, detail="La cantidad de merma debe ser mayor a 0")
    prod.stock = round(max(0.0, (prod.stock or 0.0) - payload.qty), 3)
    loss = round(payload.qty * (prod.cost or 0.0), 2)
    merma = Merma(
        product_id=prod.id,
        product_name=prod.name,
        qty=round(payload.qty, 3),
        reason=payload.reason,
        cost_loss=loss,
        user_name=current_user.full_name,
    )
    db.add(merma)
    db.commit()
    db.refresh(merma)
    log_audit(db, current_user.username, "REGISTRAR_MERMA", f"{prod.name}: -{payload.qty} {prod.unit} ({payload.reason})")
    return merma


@app.get("/api/suppliers")
def list_suppliers(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Supplier).order_by(Supplier.id.desc()).all()


@app.post("/api/suppliers")
def create_supplier(payload: SupplierCreateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = Supplier(**payload.model_dump())
    db.add(sup)
    db.commit()
    db.refresh(sup)
    return sup


# --- CLIENTES, LEALTAD Y FIADOS ---
@app.get("/api/clients")
def list_clients(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Client).order_by(Client.name).all()


@app.post("/api/clients")
def create_client(payload: ClientSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = Client(**payload.model_dump())
    db.add(client)
    db.commit()
    db.refresh(client)
    log_audit(db, current_user.username, "CREAR_CLIENTE", f"{client.name} (Alias: {client.alias})")
    return client


@app.put("/api/clients/{client_id}")
def update_client(client_id: int, payload: ClientSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    for k, v in payload.model_dump().items():
        setattr(client, k, v)
    db.commit()
    db.refresh(client)
    return client


@app.delete("/api/clients/{client_id}")
def delete_client(client_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if (client.debt or 0) > 0:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede eliminar al cliente porque tiene un saldo fiado pendiente de ${client.debt:.2f}"
        )
    client_name = client.name
    db.delete(client)
    db.commit()
    log_audit(db, current_user.username, "ELIMINAR_CLIENTE", f"Cliente eliminado: {client_name}")
    return {"ok": True}


@app.post("/api/clients/{client_id}/pay-debt")
def pay_client_debt(client_id: int, payload: DebtPaymentSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="El abono debe ser mayor a 0")
    client.debt = round(max(0.0, (client.debt or 0.0) - payload.amount), 2)
    db.commit()
    db.refresh(client)
    log_audit(db, current_user.username, "ABONO_FIADO", f"Cliente {client.name} abonó ${payload.amount:.2f} ({payload.payment_method}). Saldo restante: ${client.debt:.2f}")
    return client


# --- PUNTO DE VENTA (VENTAS Y FACTURACIÓN) ---
@app.post("/api/sales")
def create_sale(payload: SaleCreateSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="El ticket no tiene productos")

    try:
        folio = f"YAY-{datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
        subtotal = 0.0
        sale_items_objs = []
        summary_parts = []

        for item in payload.items:
            prod = db.query(Product).filter(Product.id == item.product_id).first()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Producto ID {item.product_id} no encontrado")
            current_stock = float(prod.stock or 0.0)
            if current_stock <= 0:
                raise HTTPException(status_code=400, detail=f"Producto agotado sin existencias: {prod.name}")
            if item.qty > current_stock + 0.001:
                raise HTTPException(status_code=400, detail=f"Stock insuficiente para {prod.name} (disponible: {current_stock:.3f} {prod.unit})")
            line_sub = round(float(item.qty) * float(item.unit_price), 2)
            subtotal = round(subtotal + line_sub, 2)
            prod.stock = round(max(0.0, current_stock - float(item.qty)), 3)

            sale_items_objs.append(
                SaleItem(
                    product_id=prod.id,
                    product_name=prod.name or "Producto",
                    unit=prod.unit or "kg",
                    qty=round(float(item.qty), 3),
                    unit_price=round(float(item.unit_price), 2),
                    subtotal=line_sub,
                )
            )
            summary_parts.append(f"{float(item.qty):g} {prod.unit or 'kg'} {prod.name}")

        discount_val = round(float(payload.discount or 0.0), 2)
        total = round(max(0.0, subtotal - discount_val), 2)
        received_val = round(float(payload.amount_received or total), 2)
        change_given = round(max(0.0, received_val - total), 2) if payload.payment_method == "efectivo" else 0.0

        # Actualizar cliente (crédito fiado y puntos de lealtad)
        client_obj = None
        if payload.client_id:
            client_obj = db.query(Client).filter(Client.id == payload.client_id).first()
            if client_obj:
                if payload.payment_method == "credito":
                    curr_debt = float(client_obj.debt or 0.0)
                    cred_limit = float(client_obj.credit_limit or 0.0)
                    new_debt = round(curr_debt + total, 2)
                    if cred_limit > 0 and new_debt > cred_limit:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Límite de crédito excedido para {client_obj.name} (Límite: ${cred_limit:.2f}, Saldo actual: ${curr_debt:.2f})"
                        )
                    client_obj.debt = new_debt
                earned_pts = int(total // 20)
                client_obj.points = int(client_obj.points or 0) + earned_pts

        sale = Sale(
            folio=folio,
            client_id=client_obj.id if client_obj else None,
            client_name=client_obj.name if client_obj else (payload.client_name or "Mostrador / Público General"),
            payment_method=payload.payment_method or "efectivo",
            price_tier=payload.price_tier or "menudeo",
            subtotal=subtotal,
            discount=discount_val,
            total=total,
            amount_received=received_val,
            change_given=change_given,
            is_delivery=bool(payload.is_delivery),
            cashier_name=current_user.full_name or current_user.username,
            status="completada",
            cancel_reason="",
            cancelled_by="",
            items=sale_items_objs,
        )
        db.add(sale)

        delivery_created = None
        if payload.is_delivery:
            d_folio = f"ENV-{uuid.uuid4().hex[:4].upper()}"
            d_info = payload.delivery_info
            delivery_created = Delivery(
                folio=d_folio,
                sale_folio=folio,
                client_name=sale.client_name,
                phone=(d_info.phone if d_info else "") or (client_obj.phone if client_obj else ""),
                address=(d_info.address if d_info and d_info.address else "") or (client_obj.address if client_obj and client_obj.address else "Domicilio registrado del cliente"),
                reference=(d_info.reference if d_info else "") or "",
                items_summary=", ".join(summary_parts),
                total=total,
                payment_status=(d_info.payment_status if d_info and d_info.payment_status else None) or ("Cobrar al entregar" if payload.payment_method == "efectivo" else "Pagado"),
                driver_name=(d_info.driver_name if d_info and d_info.driver_name else None) or "Por asignar",
                status="Pendiente",
            )
            db.add(delivery_created)

        db.commit()
        db.refresh(sale)
        log_audit(db, current_user.username, "VENTA", f"Folio {sale.folio} | Total ${sale.total:.2f} | {sale.payment_method}")

        created_iso = sale.created_at.isoformat() if sale.created_at else datetime.now().isoformat()
        return {
            "id": sale.id,
            "folio": sale.folio,
            "client_name": sale.client_name,
            "payment_method": sale.payment_method,
            "price_tier": sale.price_tier,
            "subtotal": sale.subtotal,
            "discount": sale.discount,
            "total": sale.total,
            "amount_received": sale.amount_received,
            "change_given": sale.change_given,
            "cashier_name": sale.cashier_name,
            "status": sale.status,
            "created_at": created_iso,
            "delivery_folio": delivery_created.folio if delivery_created else None,
            "items": [
                {
                    "product_name": i.product_name,
                    "unit": i.unit,
                    "qty": i.qty,
                    "unit_price": i.unit_price,
                    "subtotal": i.subtotal,
                }
                for i in sale.items
            ],
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al guardar la venta: {str(exc)}")


@app.post("/api/sales/{sale_id}/cancel")
def cancel_sale(sale_id: int, payload: SaleCancelSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sale = db.query(Sale).filter(Sale.id == sale_id).first()
    if not sale:
        raise HTTPException(status_code=404, detail="Recibo / Ticket no encontrado")
    if (sale.status or "completada") == "cancelada":
        raise HTTPException(status_code=400, detail="Este recibo ya fue cancelado previamente")

    # 1. Devolver existencias de cada producto al inventario
    for item in sale.items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        if prod:
            prod.stock = round((prod.stock or 0.0) + item.qty, 3)

    # 2. Si fue nota fiada (crédito), descontar la deuda al cliente
    if sale.payment_method == "credito" and sale.client_id:
        client_obj = db.query(Client).filter(Client.id == sale.client_id).first()
        if client_obj:
            client_obj.debt = round(max(0.0, (client_obj.debt or 0.0) - sale.total), 2)
            earned_pts = int(sale.total // 20)
            client_obj.points = max(0, (client_obj.points or 0) - earned_pts)

    # 3. Marcar recibo como cancelado
    sale.status = "cancelada"
    sale.cancel_reason = (payload.reason or "Cancelado por error en captura").strip()
    sale.cancelled_by = current_user.full_name
    sale.cancelled_at = datetime.now()

    db.commit()
    db.refresh(sale)
    log_audit(
        db,
        current_user.username,
        "CANCELAR_RECIBO",
        f"Folio {sale.folio} (${sale.total:.2f}) cancelado por {current_user.full_name}. Motivo: {sale.cancel_reason}",
    )
    return {
        "ok": True,
        "id": sale.id,
        "folio": sale.folio,
        "status": sale.status,
        "cancel_reason": sale.cancel_reason,
        "cancelled_by": sale.cancelled_by,
        "cancelled_at": sale.cancelled_at.isoformat(),
    }


@app.get("/api/sales")
def list_sales(
    date_str: Optional[str] = None,
    limit: int = 50,
    current_user: User = Depends(require_pos_or_admin),
    db: Session = Depends(get_db)
):
    q = db.query(Sale)
    if date_str:
        try:
            d = datetime.strptime(date_str, "%Y-%m-%d")
            start = datetime.combine(d.date(), datetime.min.time())
            end = datetime.combine(d.date(), datetime.max.time())
            q = q.filter(Sale.created_at >= start, Sale.created_at <= end)
        except ValueError:
            pass
    sales = q.order_by(Sale.created_at.desc()).limit(limit).all()
    return [
        {
            "id": s.id,
            "folio": s.folio,
            "client_name": s.client_name,
            "payment_method": s.payment_method,
            "price_tier": s.price_tier,
            "subtotal": s.subtotal,
            "discount": s.discount,
            "total": s.total,
            "amount_received": s.amount_received,
            "change_given": s.change_given,
            "cashier_name": s.cashier_name,
            "status": s.status or "completada",
            "cancel_reason": s.cancel_reason or "",
            "cancelled_by": s.cancelled_by or "",
            "created_at": s.created_at.isoformat() if s.created_at else datetime.now().isoformat(),
            "items": [
                {
                    "product_name": i.product_name,
                    "unit": i.unit,
                    "qty": i.qty,
                    "unit_price": i.unit_price,
                    "subtotal": i.subtotal,
                }
                for i in s.items
            ],
        }
        for s in sales
    ]


# --- ENVÍOS A DOMICILIO ---
@app.get("/api/deliveries")
def list_deliveries(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Delivery).order_by(Delivery.created_at.desc()).limit(100).all()


@app.put("/api/deliveries/{delivery_id}/status")
def update_delivery_status(delivery_id: int, payload: DeliveryStatusSchema, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = db.query(Delivery).filter(Delivery.id == delivery_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Pedido de envío no encontrado")
    d.status = payload.status
    if payload.driver_name:
        d.driver_name = payload.driver_name
    if payload.payment_status:
        d.payment_status = payload.payment_status
    if payload.status == "En Camino" and not d.transit_at:
        d.transit_at = datetime.now()
    if payload.status == "Entregado":
        d.delivered_at = datetime.now()
        d.payment_status = "Pagado"
    db.commit()
    db.refresh(d)
    log_audit(db, current_user.username, "ENVIO_ESTATUS", f"{d.folio} -> {d.status} ({d.driver_name})")
    return d


# --- GASTOS Y CORTE DE CAJA ---
@app.get("/api/expenses")
def list_expenses(current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    return db.query(Expense).order_by(Expense.created_at.desc()).limit(100).all()


@app.post("/api/expenses")
def create_expense(payload: ExpenseCreateSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="El monto del gasto debe ser mayor a 0")
    expense_dt = datetime.now()
    if payload.created_at:
        try:
            expense_dt = datetime.fromisoformat(payload.created_at)
        except ValueError:
            expense_dt = datetime.now()
    exp = Expense(
        concept=payload.concept,
        category=payload.category,
        amount=round(payload.amount, 2),
        user_name=current_user.full_name,
        created_at=expense_dt,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    log_audit(db, current_user.username, "GASTO", f"{exp.concept}: ${exp.amount:.2f} ({exp.created_at.strftime('%Y-%m-%d %H:%M')})")
    return exp


def _compute_day_cash_metrics(db: Session, start_date_str: str, end_date_str: Optional[str] = None, initial_fund: float = 1500.0):
    target_start = datetime.strptime(start_date_str, "%Y-%m-%d").date()
    target_end = datetime.strptime(end_date_str or start_date_str, "%Y-%m-%d").date()
    if target_end < target_start:
        target_end = target_start

    start = datetime.combine(target_start, datetime.min.time())
    end = datetime.combine(target_end, datetime.max.time())

    sales = db.query(Sale).filter(Sale.created_at >= start, Sale.created_at <= end, Sale.status != "cancelada").all()
    expenses = db.query(Expense).filter(Expense.created_at >= start, Expense.created_at <= end).all()

    cash_sales = round(sum(s.total for s in sales if s.payment_method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in sales if s.payment_method in ("transferencia", "tarjeta")), 2)
    credit_sales = round(sum(s.total for s in sales if s.payment_method == "credito"), 2)
    total_expenses = round(sum(e.amount for e in expenses), 2)
    expected_cash = round(initial_fund + cash_sales - total_expenses, 2)

    return {
        "date_str": target_start.strftime("%Y-%m-%d"),
        "end_date_str": target_end.strftime("%Y-%m-%d"),
        "is_range": target_start != target_end,
        "initial_fund": round(initial_fund, 2),
        "total_cash_sales": cash_sales,
        "total_transfer_sales": transfer_sales,
        "total_credit_sales": credit_sales,
        "total_sales_all": round(cash_sales + transfer_sales + credit_sales, 2),
        "total_expenses": total_expenses,
        "expected_cash": expected_cash,
        "tickets_count": len(sales),
    }


@app.get("/api/cash-register")
def get_cash_register(
    date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
    initial_fund: Optional[float] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    target_start = date_str or datetime.now().strftime("%Y-%m-%d")
    target_end = end_date_str or target_start
    if target_end < target_start:
        target_end = target_start

    last_opening = db.query(CashOpening).filter(CashOpening.date_str == target_start).order_by(CashOpening.id.desc()).first()
    effective_fund = initial_fund if initial_fund is not None else (last_opening.initial_fund if last_opening else 1500.0)

    metrics = _compute_day_cash_metrics(db, target_start, target_end, effective_fund)
    last_closing = db.query(CashClosing).filter(CashClosing.date_str == target_end).order_by(CashClosing.id.desc()).first()
    metrics["last_opening"] = {
        "initial_fund": last_opening.initial_fund,
        "notes": last_opening.notes or "",
        "opened_by": last_opening.opened_by,
        "opened_at": last_opening.opened_at.isoformat(),
    } if last_opening else None
    metrics["last_closing"] = {
        "declared_cash": last_closing.declared_cash,
        "difference": last_closing.difference,
        "closed_by": last_closing.closed_by,
        "closed_at": last_closing.closed_at.isoformat(),
    } if last_closing else None
    return metrics


@app.post("/api/cash-register/open")
def open_cash_register(payload: CashOpenSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    if payload.initial_fund < 0:
        raise HTTPException(status_code=400, detail="El fondo inicial no puede ser negativo")
    opening = CashOpening(
        date_str=payload.date_str,
        initial_fund=round(payload.initial_fund, 2),
        notes=(payload.notes or "").strip(),
        opened_by=current_user.full_name,
    )
    db.add(opening)
    db.commit()
    db.refresh(opening)
    log_audit(db, current_user.username, "ABRIR_CAJA", f"Fecha {payload.date_str} | Fondo inicial: ${opening.initial_fund:.2f}")
    return {
        "id": opening.id,
        "date_str": opening.date_str,
        "initial_fund": opening.initial_fund,
        "notes": opening.notes,
        "opened_by": opening.opened_by,
        "opened_at": opening.opened_at.isoformat(),
    }


@app.post("/api/cash-register/close")
def close_cash_register(payload: CashCloseSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    metrics = _compute_day_cash_metrics(db, payload.date_str, payload.date_str, payload.initial_fund)
    diff = round(payload.declared_cash - metrics["expected_cash"], 2)
    closing = CashClosing(
        date_str=payload.date_str,
        initial_fund=payload.initial_fund,
        total_cash_sales=metrics["total_cash_sales"],
        total_transfer_sales=metrics["total_transfer_sales"],
        total_credit_sales=metrics["total_credit_sales"],
        total_expenses=metrics["total_expenses"],
        expected_cash=metrics["expected_cash"],
        declared_cash=round(payload.declared_cash, 2),
        difference=diff,
        closed_by=current_user.full_name,
    )
    db.add(closing)
    db.commit()
    db.refresh(closing)
    log_audit(db, current_user.username, "CORTE_CAJA_Z", f"Fecha {payload.date_str} | Esperado: ${closing.expected_cash:.2f} | Declarado: ${closing.declared_cash:.2f} | Dif: ${diff:+.2f}")
    return closing


# --- REPORTE EJECUTIVO Y VENTAS POR PRODUCTO (EXCLUSIVO ADMINISTRADOR / DUEÑO) ---
@app.get("/api/reports/executive")
def get_executive_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    today_str = datetime.now().strftime("%Y-%m-%d")
    s_date = datetime.strptime(start_date or today_str, "%Y-%m-%d").date()
    e_date = datetime.strptime(end_date or today_str, "%Y-%m-%d").date()
    if e_date < s_date:
        e_date = s_date

    start_dt = datetime.combine(s_date, datetime.min.time())
    end_dt = datetime.combine(e_date, datetime.max.time())

    sales_all = db.query(Sale).filter(Sale.created_at >= start_dt, Sale.created_at <= end_dt).order_by(Sale.created_at.desc()).all()
    active_sales = [s for s in sales_all if (s.status or "completada") != "cancelada"]
    expenses = db.query(Expense).filter(Expense.created_at >= start_dt, Expense.created_at <= end_dt).all()
    mermas = db.query(Merma).filter(Merma.created_at >= start_dt, Merma.created_at <= end_dt).all()

    total_sales = round(sum(s.total for s in active_sales), 2)
    cash_sales = round(sum(s.total for s in active_sales if s.payment_method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in active_sales if s.payment_method in ("transferencia", "tarjeta")), 2)
    credit_sales = round(sum(s.total for s in active_sales if s.payment_method == "credito"), 2)
    total_expenses = round(sum(e.amount for e in expenses), 2)
    total_merma_loss = round(sum(m.cost_loss for m in mermas), 2)
    net_profit_est = round(total_sales - total_expenses - total_merma_loss, 2)

    prod_map = {}
    for s in active_sales:
        for item in s.items:
            key = f"{item.product_name}|{item.unit}"
            if key not in prod_map:
                prod_map[key] = {
                    "product_name": item.product_name,
                    "unit": item.unit,
                    "qty_sold": 0.0,
                    "total_amount": 0.0,
                }
            prod_map[key]["qty_sold"] = round(prod_map[key]["qty_sold"] + item.qty, 3)
            prod_map[key]["total_amount"] = round(prod_map[key]["total_amount"] + item.subtotal, 2)

    products_breakdown = sorted(prod_map.values(), key=lambda x: x["total_amount"], reverse=True)

    return {
        "start_date": s_date.strftime("%Y-%m-%d"),
        "end_date": e_date.strftime("%Y-%m-%d"),
        "summary": {
            "total_sales": total_sales,
            "cash_sales": cash_sales,
            "transfer_sales": transfer_sales,
            "credit_sales": credit_sales,
            "tickets_count": len(active_sales),
            "cancelled_count": len(sales_all) - len(active_sales),
            "total_expenses": total_expenses,
            "total_merma_loss": total_merma_loss,
            "net_profit_est": net_profit_est,
        },
        "products_breakdown": products_breakdown,
        "sales": [
            {
                "id": s.id,
                "folio": s.folio,
                "client_name": s.client_name,
                "payment_method": s.payment_method,
                "price_tier": s.price_tier,
                "subtotal": s.subtotal,
                "discount": s.discount,
                "total": s.total,
                "amount_received": s.amount_received,
                "change_given": s.change_given,
                "cashier_name": s.cashier_name,
                "status": s.status or "completada",
                "cancel_reason": s.cancel_reason or "",
                "cancelled_by": s.cancelled_by or "",
                "created_at": s.created_at.isoformat() if s.created_at else datetime.now().isoformat(),
                "items": [
                    {
                        "product_name": i.product_name,
                        "unit": i.unit,
                        "qty": i.qty,
                        "unit_price": i.unit_price,
                        "subtotal": i.subtotal,
                    }
                    for i in s.items
                ],
            }
            for s in sales_all
        ],
    }


@app.get("/api/audit-logs")
def get_audit_logs(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(60).all()


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
