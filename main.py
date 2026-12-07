import os
import json
import uuid
import base64
from datetime import datetime, date, timedelta, timezone
from typing import List, Optional

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from jose import JWTError, jwt
from passlib.context import CryptContext

# Zona horaria local de México (UTC-6) para evitar desfases con servidores en UTC (Render)
MX_TZ = timezone(timedelta(hours=-6))


def now_mx() -> datetime:
    """Devuelve la fecha y hora local actual de México (naive para compatibilidad con DB)."""
    return datetime.now(MX_TZ).replace(tzinfo=None)

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    text,
)
from sqlalchemy.orm import declarative_base, sessionmaker, Session, relationship

# ==============================================================================
# CONFIGURACIÓN DE SEGURIDAD Y BASE DE DATOS (PERSISTENTE EN NUBE O LOCAL)
# ==============================================================================
SECRET_KEY = os.environ.get("SECRET_KEY", "carniceria-yayis-clave-super-secreta-2026")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 16

os.makedirs("static", exist_ok=True)
os.makedirs("static/uploads", exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
    elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=280,
    )
else:
    SQLITE_DB_URL = "sqlite:///./yayis.db"
    engine = create_engine(SQLITE_DB_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


# ==============================================================================
# MODELOS SQLALCHEMY (TABLAS DEL ERP)
# ==============================================================================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, nullable=False, default="cajero")
    hashed_password = Column(String, nullable=False)
    active = Column(Boolean, default=True)


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    unit = Column(String, default="kg")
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
    birthday = Column(String, default="")
    credit_limit = Column(Float, default=0.0)
    debt = Column(Float, default=0.0)
    points = Column(Integer, default=0)
    notes = Column(String, default="")


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    contact = Column(String, default="")
    phone = Column(String, default="")
    notes = Column(String, default="")


class Sale(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    client_name = Column(String, default="Mostrador / Público General")
    payment_method = Column(String, default="efectivo")
    price_tier = Column(String, default="menudeo")
    subtotal = Column(Float, default=0.0)
    discount = Column(Float, default=0.0)
    total = Column(Float, default=0.0)
    amount_received = Column(Float, default=0.0)
    change_given = Column(Float, default=0.0)
    is_delivery = Column(Boolean, default=False)
    cashier_name = Column(String, default="")
    status = Column(String, default="completada")
    cancel_reason = Column(String, default="")
    cancelled_by = Column(String, default="")
    cancelled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now_mx)

    items = relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan")


class SaleItem(Base):
    __tablename__ = "sale_items"
    id = Column(Integer, primary_key=True, index=True)
    sale_id = Column(Integer, ForeignKey("sales.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    product_name = Column(String)
    unit = Column(String, default="kg")
    qty = Column(Float)
    unit_price = Column(Float)
    subtotal = Column(Float)

    sale = relationship("Sale", back_populates="items")


class Delivery(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True)
    sale_folio = Column(String, default="")
    client_name = Column(String, nullable=False)
    phone = Column(String, default="")
    address = Column(String, nullable=False)
    reference = Column(String, default="")
    items_summary = Column(Text, default="")
    total = Column(Float, default=0.0)
    payment_status = Column(String, default="Cobrar al entregar")
    driver_name = Column(String, default="Por asignar")
    status = Column(String, default="Pendiente")
    created_at = Column(DateTime, default=now_mx)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)


class Expense(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    concept = Column(String, nullable=False)
    category = Column(String, default="Insumos")
    amount = Column(Float, nullable=False)
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=now_mx)


class Merma(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    product_name = Column(String)
    qty = Column(Float, nullable=False)
    reason = Column(String, default="Hueso / Recorte")
    cost_loss = Column(Float, default=0.0)
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=now_mx)


class CashOpening(Base):
    __tablename__ = "cash_openings"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String, index=True)
    initial_fund = Column(Float, default=0.0)
    notes = Column(String, default="")
    opened_by = Column(String, default="")
    opened_at = Column(DateTime, default=now_mx)


class CashClosing(Base):
    __tablename__ = "cash_closings"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String, index=True)
    initial_fund = Column(Float, default=0.0)
    total_cash_sales = Column(Float, default=0.0)
    total_transfer_sales = Column(Float, default=0.0)
    total_credit_sales = Column(Float, default=0.0)
    total_expenses = Column(Float, default=0.0)
    expected_cash = Column(Float, default=0.0)
    declared_cash = Column(Float, default=0.0)
    difference = Column(Float, default=0.0)
    closed_by = Column(String, default="")
    closed_at = Column(DateTime, default=now_mx)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String)
    action = Column(String)
    details = Column(Text)
    created_at = Column(DateTime, default=now_mx)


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
                col_ddl = "INTEGER DEFAULT 0"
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
            "ALTER TABLE sales ALTER COLUMN client_id DROP NOT NULL",
        ]:
            try:
                with engine.begin() as conn:
                    conn.execute(text(extra_sql))
            except Exception:
                pass

        # Quitar restricciones NOT NULL heredadas en columnas no primarias
        try:
            with engine.begin() as conn:
                rows = conn.execute(text("""
                    SELECT table_name, column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name IN ('sales', 'sale_items', 'deliveries', 'products', 'clients')
                      AND is_nullable = 'NO'
                      AND column_name <> 'id'
                """)).fetchall()
                for t_name, c_name in rows:
                    try:
                        conn.execute(text(f"ALTER TABLE {t_name} ALTER COLUMN {c_name} DROP NOT NULL"))
                    except Exception:
                        pass
                # Sincronizar secuencias autoincrementales en PostgreSQL
                for seq_table in ('products', 'clients', 'sales', 'sale_items', 'deliveries', 'expenses', 'mermas', 'users'):
                    try:
                        conn.execute(text(f"""
                            SELECT setval(
                                pg_get_serial_sequence('{seq_table}', 'id'),
                                COALESCE((SELECT MAX(id) FROM {seq_table}), 0) + 1,
                                false
                            )
                        """))
                    except Exception:
                        pass
        except Exception:
            pass


auto_sync_all_columns()


# ==============================================================================
# ESQUEMAS PYDANTIC
# ==============================================================================
class UserCreateSchema(BaseModel):
    username: str
    full_name: str
    role: str
    password: str


class UserUpdateSchema(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    password: Optional[str] = None
    active: Optional[bool] = None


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


class SupplierSchema(BaseModel):
    name: str
    contact: Optional[str] = ""
    phone: Optional[str] = ""
    notes: Optional[str] = ""


class SaleItemInput(BaseModel):
    product_id: int
    qty: float
    unit_price: float


class DeliveryInput(BaseModel):
    phone: Optional[str] = ""
    address: str
    reference: Optional[str] = ""
    driver_name: Optional[str] = "Por asignar"
    payment_status: Optional[str] = "Cobrar al entregar"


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
    reason: str = "Error de captura"


class DeliveryStatusSchema(BaseModel):
    status: str
    driver_name: Optional[str] = None
    payment_status: Optional[str] = None


class ExpenseSchema(BaseModel):
    concept: str
    category: str = "Insumos"
    amount: float
    created_at: Optional[str] = None


class MermaSchema(BaseModel):
    product_id: int
    qty: float
    reason: str = "Hueso / Recorte"


class CashOpeningSchema(BaseModel):
    date_str: str
    initial_fund: float
    notes: Optional[str] = ""


class CashClosingSchema(BaseModel):
    date_str: str
    initial_fund: float
    declared_cash: float


# ==============================================================================
# UTILIDADES DE DEPENDENCIA, TOKEN Y AUDITORÍA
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


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión inválida o expirada. Inicia sesión nuevamente.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.username == username, User.active == True).first()
    if user is None:
        raise credentials_exception
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: Se requieren permisos de Administrador.",
        )
    return current_user


def require_pos_or_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role not in ("admin", "cajero"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: Tu perfil no tiene acceso a Caja / POS.",
        )
    return current_user


def log_audit(db: Session, username: str, action: str, details: str):
    entry = AuditLog(username=username, action=action, details=details)
    db.add(entry)
    db.commit()


def parse_date_safe(date_str: str) -> date:
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").date()
    except Exception:
        return now_mx().date()


# ==============================================================================
# DATOS INICIALES (SOLO SI LA BASE ESTÁ VACÍA)
# ==============================================================================
def seed_initial_data():
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            users = [
                User(username="admin", full_name="Administrador Carnicería Yayis", role="admin", hashed_password=get_password_hash("yayis2026")),
                User(username="caja1", full_name="Mostrador Caja 1", role="cajero", hashed_password=get_password_hash("caja2026")),
                User(username="reparto1", full_name="Carlos Repartidor", role="repartidor", hashed_password=get_password_hash("reparto2026")),
            ]
            db.add_all(users)
            db.commit()

        if db.query(Product).count() == 0:
            products = [
                Product(sku="RES-001", name="Bistec de Diezmillo de Res", category="Res", unit="kg", price_retail=228.0, price_wholesale=205.0, cost=165.0, stock=45.0, min_stock=10.0, image_url="https://images.unsplash.com/photo-1603048297172-c92544798d5a?w=400&q=80"),
                Product(sku="RES-002", name="Carne Molida Especial 90/10", category="Res", unit="kg", price_retail=189.0, price_wholesale=172.0, cost=135.0, stock=38.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1588168333986-5078d3ae3976?w=400&q=80"),
                Product(sku="RES-003", name="Arrachera Marinada Premium", category="Res", unit="kg", price_retail=275.0, price_wholesale=248.0, cost=198.0, stock=22.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1544025162-d76694265947?w=400&q=80"),
                Product(sku="CER-001", name="Costilla Cargada de Cerdo", category="Cerdo", unit="kg", price_retail=148.0, price_wholesale=134.0, cost=102.0, stock=30.0, min_stock=8.0, image_url="https://images.unsplash.com/photo-1607623814075-e51df1bdc82f?w=400&q=80"),
                Product(sku="CER-002", name="Chuleta Ahumada de Cerdo", category="Cerdo", unit="kg", price_retail=138.0, price_wholesale=124.0, cost=95.0, stock=26.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1432139555190-58524dae6a55?w=400&q=80"),
                Product(sku="POL-001", name="Pechuga de Pollo Sin Hueso", category="Pollo", unit="kg", price_retail=132.0, price_wholesale=118.0, cost=88.0, stock=35.0, min_stock=10.0, image_url="https://images.unsplash.com/photo-1604503468506-a8da13d82791?w=400&q=80"),
                Product(sku="PRO-001", name="Chorizo Artesanal Yayis", category="Procesados", unit="kg", price_retail=145.0, price_wholesale=130.0, cost=90.0, stock=18.0, min_stock=5.0, image_url="https://images.unsplash.com/photo-1585325701165-351af916e581?w=400&q=80"),
                Product(sku="ABA-001", name="Carbón Vegetal Mezquite 3kg", category="Abarrotes", unit="pza", price_retail=65.0, price_wholesale=55.0, cost=38.0, stock=25.0, min_stock=6.0, image_url="https://images.unsplash.com/photo-1555939594-58d7cb561ad1?w=400&q=80"),
            ]
            db.add_all(products)
            db.commit()

        if db.query(Client).count() == 0:
            clients = [
                Client(name="Taquería El Pastorcito", alias="Taquería Don Pepe", phone="9611234567", address="Av. Central #412", birthday="1985-06-15", credit_limit=5000.0, debt=1250.0, points=180, notes="Cliente mayorista"),
                Client(name="Sra. Rosa María Hernández", alias="Doña Rosita", phone="9619876543", address="Calle 5a Poniente #118", birthday=now_mx().strftime("%Y-%m-%d"), credit_limit=1500.0, debt=0.0, points=95, notes="Compra semanal"),
            ]
            db.add_all(clients)
            db.commit()

        if db.query(Supplier).count() == 0:
            suppliers = [
                Supplier(name="Frigorífico del Sureste S.A.", contact="Ing. Roberto Méndez", phone="9612003344", notes="Entrega canales martes y viernes"),
                Supplier(name="Avícola San Juan", contact="Lic. Patricia Gómez", phone="9615558899", notes="Pollo fresco diario 6:30 AM"),
            ]
            db.add_all(suppliers)
            db.commit()
    finally:
        db.close()


seed_initial_data()


# ==============================================================================
# INSTANCIA FASTAPI Y RUTAS
# ==============================================================================
app = FastAPI(title="Carnicería Yayis - POS & ERP Integral", version="2.9.0")

app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

PRODUCTS_CACHE: Optional[list] = None


def invalidate_products_cache():
    global PRODUCTS_CACHE
    PRODUCTS_CACHE = None


app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def serve_spa():
    return FileResponse("static/index.html")


# ------------------------------------------------------------------------------
# SUBIDA DE FOTOS (PERSISTENTE COMO DATA URL PARA LA NUBE)
# ------------------------------------------------------------------------------
@app.post("/api/upload-image")
async def upload_product_image(
    file: UploadFile = File(...),
    current_user: User = Depends(require_admin),
):
    allowed_types = {"image/jpeg", "image/png", "image/webp", "image/gif"}
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Formato no válido. Sube JPG, PNG o WEBP.")

    content = await file.read()
    if len(content) > 3 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen pesa más de 3 MB. Elige una más ligera.")

    b64_str = base64.b64encode(content).decode("utf-8")
    data_url = f"data:{file.content_type};base64,{b64_str}"
    return {"image_url": data_url}


# ------------------------------------------------------------------------------
# AUTENTICACIÓN Y USUARIOS
# ------------------------------------------------------------------------------
@app.post("/api/auth/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username.strip()).first()
    if not user or not user.active or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

    token = create_access_token(data={"sub": user.username, "role": user.role})
    log_audit(db, user.username, "LOGIN", f"Inicio de sesión ({user.role})")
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
def read_users_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role,
    }


@app.get("/api/users")
def list_users(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id.asc()).all()
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "active": u.active} for u in users]


@app.post("/api/users")
def create_user(payload: UserCreateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == payload.username.strip()).first():
        raise HTTPException(status_code=400, detail="Ese nombre de usuario ya existe")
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
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.password:
        user.hashed_password = get_password_hash(payload.password)
    if payload.active is not None:
        if user.username == "admin" and not payload.active:
            raise HTTPException(status_code=400, detail="No puedes desactivar la cuenta principal admin")
        user.active = payload.active
    db.commit()
    log_audit(db, current_user.username, "EDITAR_USUARIO", f"Editó usuario {user.username}")
    return {"status": "ok"}


# ------------------------------------------------------------------------------
# PRODUCTOS E INVENTARIO
# ------------------------------------------------------------------------------
@app.get("/api/products")
def list_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    global PRODUCTS_CACHE
    if PRODUCTS_CACHE is not None:
        return PRODUCTS_CACHE
    rows = db.query(Product).filter(Product.active == True).order_by(Product.category, Product.name).all()
    PRODUCTS_CACHE = [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "unit": p.unit,
            "price_retail": p.price_retail,
            "price_wholesale": p.price_wholesale,
            "cost": p.cost,
            "stock": p.stock,
            "min_stock": p.min_stock,
            "image_url": p.image_url or "",
            "active": p.active,
        }
        for p in rows
    ]
    return PRODUCTS_CACHE


@app.post("/api/products")
def create_product(payload: ProductSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        sku_clean = payload.sku.strip().upper()
        existing = db.query(Product).filter(Product.sku == sku_clean).first()
        data_dict = payload.model_dump()
        data_dict["sku"] = sku_clean
        data_dict["image_url"] = data_dict.get("image_url") or ""
        if existing:
            if not existing.active:
                for k, v in data_dict.items():
                    setattr(existing, k, v)
                existing.active = True
                db.commit()
                db.refresh(existing)
                invalidate_products_cache()
                return existing
            raise HTTPException(status_code=400, detail="Ya existe un producto con ese código SKU")
        if DATABASE_URL:
            try:
                db.execute(text("SELECT setval(pg_get_serial_sequence('products', 'id'), COALESCE((SELECT MAX(id) FROM products), 0) + 1, false)"))
            except Exception:
                pass
        prod = Product(**data_dict, active=True)
        db.add(prod)
        db.commit()
        db.refresh(prod)
        invalidate_products_cache()
        log_audit(db, current_user.username, "CREAR_PRODUCTO", f"{prod.sku} - {prod.name} (${prod.price_retail})")
        return prod
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en base de datos al crear producto: {str(exc)}")


@app.put("/api/products/{product_id}")
def update_product(product_id: int, payload: ProductSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        prod = db.query(Product).filter(Product.id == product_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        sku_clean = payload.sku.strip().upper()
        conflict = db.query(Product).filter(Product.sku == sku_clean, Product.id != product_id).first()
        if conflict:
            if not conflict.active:
                conflict.sku = f"{conflict.sku}-DEL-{conflict.id}"
                db.flush()
            else:
                raise HTTPException(status_code=400, detail=f"El código SKU {sku_clean} ya pertenece a otro producto ({conflict.name})")
        prod.sku = sku_clean
        prod.name = payload.name.strip()
        prod.category = payload.category.strip()
        prod.unit = payload.unit.strip() or "kg"
        prod.price_retail = round(float(payload.price_retail or 0.0), 2)
        prod.price_wholesale = round(float(payload.price_wholesale or payload.price_retail or 0.0), 2)
        prod.cost = round(float(payload.cost or 0.0), 2)
        prod.stock = round(float(payload.stock or 0.0), 3)
        prod.min_stock = round(float(payload.min_stock or 0.0), 3)
        prod.image_url = (payload.image_url or "").strip()
        prod.active = True
        db.commit()
        db.refresh(prod)
        invalidate_products_cache()
        log_audit(db, current_user.username, "EDITAR_PRODUCTO", f"{prod.sku} - {prod.name}")
        return prod
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en base de datos al actualizar producto: {str(exc)}")


@app.delete("/api/products/{product_id}")
def delete_product(product_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    try:
        prod = db.query(Product).filter(Product.id == product_id).first()
        if not prod:
            raise HTTPException(status_code=404, detail="Producto no encontrado")
        prod_sku = prod.sku
        prod_name = prod.name
        prod.active = False
        prod.sku = f"{prod.sku}-DEL-{prod.id}"
        db.commit()
        invalidate_products_cache()
        log_audit(db, current_user.username, "ELIMINAR_PRODUCTO", f"{prod_sku} - {prod_name}")
        return {"status": "deleted"}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en base de datos al eliminar producto: {str(exc)}")


# ------------------------------------------------------------------------------
# CLIENTES Y LEALTAD (CRM)
# ------------------------------------------------------------------------------
@app.get("/api/clients")
def list_clients(current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    return db.query(Client).order_by(Client.name.asc()).all()


@app.post("/api/clients")
def create_client(payload: ClientSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    try:
        if DATABASE_URL:
            try:
                db.execute(text("SELECT setval(pg_get_serial_sequence('clients', 'id'), COALESCE((SELECT MAX(id) FROM clients), 0) + 1, false)"))
            except Exception:
                pass
        client = Client(**payload.model_dump())
        db.add(client)
        db.commit()
        db.refresh(client)
        log_audit(db, current_user.username, "CREAR_CLIENTE", f"Cliente {client.name}")
        return client
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en base de datos al crear cliente: {str(exc)}")


@app.put("/api/clients/{client_id}")
def update_client(client_id: int, payload: ClientSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    try:
        client = db.query(Client).filter(Client.id == client_id).first()
        if not client:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        for k, v in payload.model_dump().items():
            setattr(client, k, v)
        db.commit()
        db.refresh(client)
        return client
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error en base de datos al actualizar cliente: {str(exc)}")


@app.delete("/api/clients/{client_id}")
def delete_client(client_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if (client.debt or 0) > 0:
        raise HTTPException(status_code=400, detail=f"No puedes eliminar a {client.name} porque aún tiene un saldo fiado de ${client.debt:.2f}")
    db.query(Sale).filter(Sale.client_id == client_id).update({"client_id": None})
    client_name = client.name
    db.delete(client)
    db.commit()
    log_audit(db, current_user.username, "ELIMINAR_CLIENTE", f"Eliminó cliente {client_name}")
    return {"status": "deleted"}


@app.post("/api/clients/{client_id}/pay-debt")
def pay_client_debt(client_id: int, payload: DebtPaymentSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="El abono debe ser mayor a $0")

    client.debt = round(max(0.0, client.debt - payload.amount), 2)
    folio = f"ABO-{uuid.uuid4().hex[:5].upper()}"
    abono_sale = Sale(
        folio=folio,
        client_id=client.id,
        client_name=f"{client.name} (Abono Fiado)",
        payment_method=payload.payment_method,
        price_tier="abono",
        subtotal=payload.amount,
        discount=0.0,
        total=payload.amount,
        amount_received=payload.amount,
        change_given=0.0,
        is_delivery=False,
        cashier_name=current_user.full_name,
        status="completada",
    )
    db.add(abono_sale)
    db.commit()
    log_audit(db, current_user.username, "ABONO_FIADO", f"Cliente {client.name} abonó ${payload.amount:.2f} ({payload.payment_method})")
    return {"status": "ok", "new_debt": client.debt}


# ------------------------------------------------------------------------------
# PROVEEDORES
# ------------------------------------------------------------------------------
@app.get("/api/suppliers")
def list_suppliers(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Supplier).order_by(Supplier.name).all()


@app.post("/api/suppliers")
def create_supplier(payload: SupplierSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = Supplier(**payload.model_dump())
    db.add(sup)
    db.commit()
    db.refresh(sup)
    return sup


# ------------------------------------------------------------------------------
# VENTAS POS, CANCELACIÓN DE RECIBOS Y ENVÍO A DOMICILIO
# ------------------------------------------------------------------------------
@app.post("/api/sales")
def create_sale(payload: SaleCreateSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="El ticket no tiene productos")

    try:
        folio = f"YAY-{now_mx().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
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
        previous_debt = 0.0
        current_debt = 0.0
        if payload.client_id:
            client_obj = db.query(Client).filter(Client.id == payload.client_id).first()
            if client_obj:
                previous_debt = round(float(client_obj.debt or 0.0), 2)
                current_debt = previous_debt
                if payload.payment_method == "credito":
                    cred_limit = float(client_obj.credit_limit or 0.0)
                    new_debt = round(previous_debt + total, 2)
                    if cred_limit > 0 and new_debt > cred_limit:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Límite de crédito excedido para {client_obj.name} (Límite: ${cred_limit:.2f}, Saldo actual: ${previous_debt:.2f})"
                        )
                    client_obj.debt = new_debt
                    current_debt = new_debt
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
            created_at=now_mx(),
        )
        db.add(sale)
        db.flush()

        for si in sale_items_objs:
            si.sale_id = sale.id
            db.add(si)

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
                created_at=now_mx(),
            )
            db.add(delivery_created)

        db.commit()
        db.refresh(sale)
        invalidate_products_cache()
        log_audit(db, current_user.username, "VENTA", f"Folio {sale.folio} | Total ${sale.total:.2f} | {sale.payment_method}")

        created_iso = sale.created_at.isoformat() if sale.created_at else now_mx().isoformat()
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
            "previous_debt": previous_debt if payload.payment_method == "credito" else None,
            "current_debt": current_debt if payload.payment_method == "credito" else None,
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
        raise HTTPException(status_code=404, detail="Recibo no encontrado")
    if (sale.status or "completada") == "cancelada":
        raise HTTPException(status_code=400, detail="Este recibo ya fue cancelado previamente")

    for item in sale.items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        if prod:
            prod.stock = round((prod.stock or 0.0) + item.qty, 3)

    if sale.payment_method == "credito" and sale.client_id:
        client_obj = db.query(Client).filter(Client.id == sale.client_id).first()
        if client_obj:
            client_obj.debt = round(max(0.0, (client_obj.debt or 0.0) - sale.total), 2)

    sale.status = "cancelada"
    sale.cancel_reason = payload.reason.strip() or "Cancelado por administrador"
    sale.cancelled_by = current_user.full_name
    sale.cancelled_at = now_mx()

    db.commit()
    invalidate_products_cache()
    log_audit(db, current_user.username, "CANCELAR_RECIBO", f"Canceló {sale.folio} por ${sale.total:.2f} | Motivo: {sale.cancel_reason}")
    return {"status": "cancelled", "folio": sale.folio}


@app.get("/api/sales")
def list_sales(date_str: Optional[str] = None, limit: int = 50, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Sale).order_by(Sale.created_at.desc())
    if date_str:
        target = parse_date_safe(date_str)
        start_dt = datetime.combine(target, datetime.min.time())
        end_dt = datetime.combine(target, datetime.max.time())
        q = q.filter(Sale.created_at >= start_dt, Sale.created_at <= end_dt)
    sales = q.limit(limit).all()
    return [
        {
            "id": s.id,
            "folio": s.folio,
            "client_name": s.client_name,
            "payment_method": s.payment_method,
            "total": s.total,
            "amount_received": s.amount_received,
            "change_given": s.change_given,
            "cashier_name": s.cashier_name,
            "is_delivery": s.is_delivery,
            "status": s.status or "completada",
            "cancel_reason": s.cancel_reason or "",
            "cancelled_by": s.cancelled_by or "",
            "created_at": s.created_at.isoformat(),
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


# ------------------------------------------------------------------------------
# ENVÍOS A DOMICILIO
# ------------------------------------------------------------------------------
@app.get("/api/deliveries")
def list_deliveries(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = db.query(Delivery).order_by(Delivery.created_at.desc()).limit(100).all()
    return [
        {
            "id": d.id,
            "folio": d.folio,
            "sale_folio": d.sale_folio,
            "client_name": d.client_name,
            "phone": d.phone,
            "address": d.address,
            "reference": d.reference,
            "items_summary": d.items_summary,
            "total": d.total,
            "payment_status": d.payment_status,
            "driver_name": d.driver_name,
            "status": d.status,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "transit_at": d.transit_at.isoformat() if d.transit_at else None,
            "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
        }
        for d in items
    ]


@app.put("/api/deliveries/{delivery_id}/status")
def update_delivery_status(delivery_id: int, payload: DeliveryStatusSchema, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    d = db.query(Delivery).filter(Delivery.id == delivery_id).first()
    if not d:
        raise HTTPException(status_code=404, detail="Envío no encontrado")

    now = now_mx()
    d.status = payload.status
    if payload.driver_name:
        d.driver_name = payload.driver_name
    if payload.payment_status:
        d.payment_status = payload.payment_status

    if payload.status == "En Camino" and not d.transit_at:
        d.transit_at = now
    if payload.status == "Entregado":
        d.delivered_at = now
        if d.payment_status == "Cobrar al entregar":
            d.payment_status = "Pagado"

    db.commit()
    log_audit(db, current_user.username, "ENVIO_ESTATUS", f"{d.folio} -> {d.status}")
    return {"status": "ok"}


# ------------------------------------------------------------------------------
# GASTOS, MERMAS Y CORTE DE CAJA (DIARIO Y POR RANGO DE FECHAS)
# ------------------------------------------------------------------------------
@app.get("/api/expenses")
def list_expenses(current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    return db.query(Expense).order_by(Expense.created_at.desc()).limit(60).all()


@app.post("/api/expenses")
def create_expense(payload: ExpenseSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    exp_dt = now_mx()
    if payload.created_at:
        try:
            exp_dt = datetime.fromisoformat(payload.created_at)
        except Exception:
            exp_dt = now_mx()

    exp = Expense(
        concept=payload.concept,
        category=payload.category,
        amount=payload.amount,
        created_by=current_user.full_name,
        created_at=exp_dt,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    log_audit(db, current_user.username, "GASTO", f"{exp.concept} (${exp.amount:.2f}) [{exp_dt.strftime('%Y-%m-%d %H:%M')}]")
    return exp


@app.get("/api/mermas")
def list_mermas(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Merma).order_by(Merma.created_at.desc()).limit(60).all()


@app.post("/api/mermas")
def create_merma(payload: MermaSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = round(max(0.0, (prod.stock or 0.0) - payload.qty), 3)
    cost_loss = round(payload.qty * (prod.cost or 0.0), 2)
    merma = Merma(
        product_id=prod.id,
        product_name=prod.name,
        qty=payload.qty,
        reason=payload.reason,
        cost_loss=cost_loss,
        created_by=current_user.full_name,
    )
    db.add(merma)
    db.commit()
    db.refresh(merma)
    invalidate_products_cache()
    log_audit(db, current_user.username, "MERMA", f"{prod.name}: -{payload.qty} {prod.unit} (${cost_loss:.2f})")
    return merma


@app.post("/api/cash-register/open")
def open_cash_register(payload: CashOpeningSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    opening = CashOpening(
        date_str=payload.date_str,
        initial_fund=round(payload.initial_fund, 2),
        notes=(payload.notes or "").strip(),
        opened_by=current_user.full_name,
    )
    db.add(opening)
    db.commit()
    db.refresh(opening)
    log_audit(db, current_user.username, "APERTURA_CAJA", f"Fecha {payload.date_str} | Fondo inicial: ${opening.initial_fund:.2f}")
    return {
        "id": opening.id,
        "date_str": opening.date_str,
        "initial_fund": opening.initial_fund,
        "notes": opening.notes,
        "opened_by": opening.opened_by,
        "opened_at": opening.opened_at.isoformat(),
    }


@app.get("/api/cash-register")
def get_cash_register(
    date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
    initial_fund: Optional[float] = None,
    current_user: User = Depends(require_pos_or_admin),
    db: Session = Depends(get_db),
):
    start_d = parse_date_safe(date_str) if date_str else now_mx().date()
    end_d = parse_date_safe(end_date_str) if end_date_str else start_d
    if end_d < start_d:
        start_d, end_d = end_d, start_d

    start_str = start_d.strftime("%Y-%m-%d")
    end_str = end_d.strftime("%Y-%m-%d")
    start_dt = datetime.combine(start_d, datetime.min.time())
    end_dt = datetime.combine(end_d, datetime.max.time())

    sales = db.query(Sale).filter(Sale.created_at >= start_dt, Sale.created_at <= end_dt).all()
    active_sales = [s for s in sales if (s.status or "completada") != "cancelada"]
    expenses = db.query(Expense).filter(Expense.created_at >= start_dt, Expense.created_at <= end_dt).all()

    last_opening = (
        db.query(CashOpening)
        .filter(CashOpening.date_str >= start_str, CashOpening.date_str <= end_str)
        .order_by(CashOpening.opened_at.desc())
        .first()
    )

    last_closing = (
        db.query(CashClosing)
        .filter(CashClosing.date_str >= start_str, CashClosing.date_str <= end_str)
        .order_by(CashClosing.closed_at.desc())
        .first()
    )

    effective_initial_fund = (
        float(initial_fund)
        if initial_fund is not None
        else (float(last_opening.initial_fund) if last_opening else 1500.0)
    )

    cash_sales = round(sum(s.total for s in active_sales if s.payment_method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in active_sales if s.payment_method in ("transferencia", "tarjeta")), 2)
    credit_sales = round(sum(s.total for s in active_sales if s.payment_method == "credito"), 2)
    total_expenses = round(sum(e.amount for e in expenses), 2)
    expected_cash = round(effective_initial_fund + cash_sales - total_expenses, 2)

    return {
        "date_str": start_str,
        "end_date_str": end_str,
        "is_range": start_str != end_str,
        "initial_fund": effective_initial_fund,
        "total_cash_sales": cash_sales,
        "total_transfer_sales": transfer_sales,
        "total_credit_sales": credit_sales,
        "total_expenses": total_expenses,
        "expected_cash": expected_cash,
        "tickets_count": len(active_sales),
        "last_opening": {
            "initial_fund": last_opening.initial_fund,
            "notes": last_opening.notes,
            "opened_by": last_opening.opened_by,
            "opened_at": last_opening.opened_at.isoformat(),
        }
        if last_opening
        else None,
        "last_closing": {
            "declared_cash": last_closing.declared_cash,
            "difference": last_closing.difference,
            "closed_by": last_closing.closed_by,
            "closed_at": last_closing.closed_at.isoformat(),
        }
        if last_closing
        else None,
    }


@app.post("/api/cash-register/close")
def close_cash_register(payload: CashClosingSchema, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    metrics = get_cash_register(date_str=payload.date_str, end_date_str=payload.date_str, initial_fund=payload.initial_fund, current_user=current_user, db=db)
    diff = round(payload.declared_cash - metrics["expected_cash"], 2)
    closing = CashClosing(
        date_str=payload.date_str,
        initial_fund=payload.initial_fund,
        total_cash_sales=metrics["total_cash_sales"],
        total_transfer_sales=metrics["total_transfer_sales"],
        total_credit_sales=metrics["total_credit_sales"],
        total_expenses=metrics["total_expenses"],
        expected_cash=metrics["expected_cash"],
        declared_cash=payload.declared_cash,
        difference=diff,
        closed_by=current_user.full_name,
    )
    db.add(closing)
    db.commit()
    log_audit(db, current_user.username, "CORTE_Z", f"Fecha {payload.date_str} | Esperado: ${metrics['expected_cash']:.2f} | Declarado: ${payload.declared_cash:.2f} | Dif: ${diff:.2f}")
    return closing


# ------------------------------------------------------------------------------
# REPORTE REMOTO EJECUTIVO, DESGLOSE POR PRODUCTO Y BITÁCORA
# ------------------------------------------------------------------------------
@app.get("/api/reports/executive")
def executive_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    start_d = parse_date_safe(start_date) if start_date else now_mx().date()
    end_d = parse_date_safe(end_date) if end_date else start_d
    start_dt = datetime.combine(start_d, datetime.min.time())
    end_dt = datetime.combine(end_d, datetime.max.time())

    sales = db.query(Sale).filter(Sale.created_at >= start_dt, Sale.created_at <= end_dt).order_by(Sale.created_at.desc()).all()
    active_sales = [s for s in sales if (s.status or "completada") != "cancelada"]
    cancelled_sales = [s for s in sales if (s.status or "completada") == "cancelada"]

    expenses = db.query(Expense).filter(Expense.created_at >= start_dt, Expense.created_at <= end_dt).all()
    mermas = db.query(Merma).filter(Merma.created_at >= start_dt, Merma.created_at <= end_dt).all()

    total_sales = round(sum(s.total for s in active_sales), 2)
    total_expenses = round(sum(e.amount for e in expenses), 2)
    total_merma_loss = round(sum(m.cost_loss for m in mermas), 2)

    product_summary = {}
    for s in active_sales:
        for item in s.items:
            key = (item.product_name, item.unit or "kg")
            if key not in product_summary:
                product_summary[key] = {
                    "product_name": item.product_name,
                    "unit": item.unit or "kg",
                    "qty_sold": 0.0,
                    "total_amount": 0.0,
                }
            product_summary[key]["qty_sold"] = round(product_summary[key]["qty_sold"] + item.qty, 3)
            product_summary[key]["total_amount"] = round(product_summary[key]["total_amount"] + item.subtotal, 2)

    products_breakdown = sorted(product_summary.values(), key=lambda x: x["total_amount"], reverse=True)

    return {
        "start_date": start_d.strftime("%Y-%m-%d"),
        "end_date": end_d.strftime("%Y-%m-%d"),
        "summary": {
            "total_sales": total_sales,
            "total_expenses": total_expenses,
            "total_merma_loss": total_merma_loss,
            "net_profit_est": round(total_sales - total_expenses - total_merma_loss, 2),
            "tickets_count": len(active_sales),
            "cancelled_count": len(cancelled_sales),
        },
        "products_breakdown": products_breakdown,
        "sales": [
            {
                "id": s.id,
                "folio": s.folio,
                "client_name": s.client_name,
                "payment_method": s.payment_method,
                "total": s.total,
                "amount_received": s.amount_received,
                "change_given": s.change_given,
                "cashier_name": s.cashier_name,
                "status": s.status or "completada",
                "cancel_reason": s.cancel_reason or "",
                "cancelled_by": s.cancelled_by or "",
                "created_at": s.created_at.isoformat(),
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
        ],
    }


@app.get("/api/audit-logs")
def get_audit_logs(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(60).all()
    return [
        {
            "id": l.id,
            "username": l.username,
            "action": l.action,
            "details": l.details,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


@app.post("/api/admin/reset-operations")
def reset_operations_keep_inventory(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """
    Limpia ventas, partidas de venta, envíos a domicilio, gastos, mermas,
    aperturas/cierres de caja, bitácora y saldos fiados/puntos de clientes,
    conservando intactos todos los productos, existencias, fotos y usuarios.
    """
    try:
        db.query(SaleItem).delete()
        db.query(Sale).delete()
        db.query(Delivery).delete()
        db.query(Expense).delete()
        db.query(Merma).delete()
        db.query(CashOpening).delete()
        db.query(CashClosing).delete()
        db.query(AuditLog).delete()
        db.query(Client).update({"debt": 0.0, "points": 0})
        db.commit()
        log_audit(db, current_user.username, "REINICIO_CERO", "Limpieza operativa ejecutada (inventario, fotos y usuarios conservados)")
        return {"status": "ok"}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Error al reiniciar operaciones: {str(exc)}")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
