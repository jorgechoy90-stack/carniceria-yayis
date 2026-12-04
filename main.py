import os
import json
import uuid
import base64
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, Text, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt

# ==============================================================================
# 1. CONFIGURACIÓN GENERAL Y BASE DE DATOS (SQLite Local o PostgreSQL Nube)
# ==============================================================================
SECRET_KEY = os.environ.get("SECRET_KEY", "CARNICERIA_YAYIS_SUPER_SECRETO_2026_CAMBIAR_EN_PROD")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 14  # 14 horas de turno

# Si defines DATABASE_URL (ej. Render / Neon PostgreSQL), se conecta automáticamente a la nube
DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    engine = create_engine(DATABASE_URL)
else:
    SQLALCHEMY_DATABASE_URL = "sqlite:///./yayis.db"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

os.makedirs("static/uploads", exist_ok=True)


# ==============================================================================
# 2. MODELOS DE BASE DE DATOS (TABLAS SQL)
# ==============================================================================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, default="cajero")  # admin | cajero | repartidor
    hashed_password = Column(String, nullable=False)
    active = Column(Boolean, default=True)


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)  # res | puerco | pollo | preparados | insumos
    unit = Column(String, default="kg")        # kg | pza
    price = Column(Float, nullable=False)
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
    phone = Column(String, nullable=False)
    address = Column(String, default="")
    birthday = Column(String, default="")
    debt = Column(Float, default=0.0)
    notes = Column(Text, default="")


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    phone = Column(String, default="")
    concept = Column(String, nullable=False)
    amount = Column(Float, default=0.0)
    due_date = Column(String, nullable=False)  # YYYY-MM-DD
    paid = Column(Boolean, default=False)
    paid_at = Column(DateTime, nullable=True)


class Sale(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True, index=True)
    folio = Column(String, unique=True, index=True, nullable=False)
    client_id = Column(Integer, nullable=True)
    client_name = Column(String, default="Mostrador / Público General")
    payment_method = Column(String, nullable=False)  # efectivo | transferencia | credito
    subtotal = Column(Float, nullable=False)
    total = Column(Float, nullable=False)
    amount_received = Column(Float, default=0.0)
    change_given = Column(Float, default=0.0)
    items_json = Column(Text, nullable=False)
    cashier_name = Column(String, default="Sistema")
    status = Column(String, default="completada")  # completada | cancelada
    cancel_reason = Column(String, default="")
    cancelled_by = Column(String, default="")
    cancelled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.now)


class Delivery(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    code = Column(String, unique=True, index=True, nullable=False)
    sale_folio = Column(String, default="")
    client_name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, nullable=False)
    reference = Column(String, default="")
    driver = Column(String, default="Moto 1")
    payment_status = Column(String, default="Pagado")  # Pagado | Cobrar al entregar
    total = Column(Float, default=0.0)
    items_summary = Column(Text, default="")
    status = Column(String, default="Pendiente")  # Pendiente | En Camino | Entregado
    created_at = Column(DateTime, default=datetime.now)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)


class Expense(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    concept = Column(String, nullable=False)
    category = Column(String, default="Operativo")
    amount = Column(Float, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class Merma(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, nullable=False)
    product_name = Column(String, nullable=False)
    quantity = Column(Float, nullable=False)
    reason = Column(String, nullable=False)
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


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False)
    action = Column(String, nullable=False)
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)


Base.metadata.create_all(bind=engine)


# Migración automática universal: garantiza que TODAS las columnas de TODAS las tablas existan sin borrar datos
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
# 3. ESQUEMAS PYDANTIC (VALIDACIÓN DE DATOS)
# ==============================================================================
class ProductCreate(BaseModel):
    sku: str
    name: str
    category: str
    unit: str = "kg"
    price: float
    cost: float = 0.0
    stock: float = 0.0
    min_stock: float = 5.0
    image_url: Optional[str] = ""


class ProductUpdate(BaseModel):
    sku: Optional[str] = None
    name: Optional[str] = None
    category: Optional[str] = None
    unit: Optional[str] = None
    price: Optional[float] = None
    cost: Optional[float] = None
    stock: Optional[float] = None
    min_stock: Optional[float] = None
    image_url: Optional[str] = None


class ClientCreate(BaseModel):
    name: str
    alias: Optional[str] = ""
    phone: str
    address: Optional[str] = ""
    birthday: Optional[str] = ""
    debt: float = 0.0
    notes: Optional[str] = ""


class DebtPayment(BaseModel):
    amount: float


class SupplierCreate(BaseModel):
    name: str
    phone: Optional[str] = ""
    concept: str
    amount: float
    due_date: str


class SupplierUpdate(BaseModel):
    name: str
    phone: Optional[str] = ""
    concept: str
    amount: float
    due_date: str


class SaleItemSchema(BaseModel):
    product_id: int
    sku: str
    name: str
    unit: str
    price: float
    qty: float
    note: Optional[str] = ""


class SaleCreate(BaseModel):
    client_id: Optional[int] = None
    client_name: str = "Mostrador / Público General"
    payment_method: str
    amount_received: float = 0.0
    items: List[SaleItemSchema]
    create_delivery: bool = False
    delivery_phone: Optional[str] = ""
    delivery_address: Optional[str] = ""
    delivery_reference: Optional[str] = ""
    delivery_driver: Optional[str] = "Moto 1"


class SaleCancelSchema(BaseModel):
    reason: Optional[str] = "Error de captura"


class DeliveryCreate(BaseModel):
    sale_folio: Optional[str] = ""
    client_name: str
    phone: str
    address: str
    reference: Optional[str] = ""
    driver: str = "Moto 1"
    payment_status: str = "Pagado"
    total: float = 0.0
    items_summary: Optional[str] = ""


class DeliveryStatusUpdate(BaseModel):
    status: str


class ExpenseCreate(BaseModel):
    concept: str
    category: str = "Operativo"
    amount: float


class MermaCreate(BaseModel):
    product_id: int
    quantity: float
    reason: str


class CashCloseSchema(BaseModel):
    date_str: str
    initial_fund: float
    declared_cash: float


class UserCreateSchema(BaseModel):
    username: str
    full_name: str
    role: str = "cajero"
    password: str


class UserUpdateSchema(BaseModel):
    full_name: str
    role: str
    active: bool = True
    password: Optional[str] = ""


# ==============================================================================
# 4. SEGURIDAD, AUTENTICACIÓN Y SEED INICIAL
# ==============================================================================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password):
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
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
    user = db.query(User).filter(User.username == username, User.active == True).first()
    if user is None:
        raise credentials_exception
    return user


def require_admin(current_user: User = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: Se requieren privilegios de Administrador"
        )
    return current_user


def require_pos_or_admin(current_user: User = Depends(get_current_user)):
    if current_user.role not in ("admin", "cajero"):
        raise HTTPException(
            status_code=403,
            detail="Acceso denegado: Tu perfil de Repartidor es solo de consulta en Envíos a Domicilio"
        )
    return current_user


def log_audit(db: Session, username: str, action: str, detail: str = ""):
    db.add(AuditLog(username=username, action=action, detail=detail))
    db.commit()


def seed_initial_data():
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            db.add_all([
                User(username="admin", full_name="Dueño / Administrador Yayis", role="admin", hashed_password=get_password_hash("yayis2026")),
                User(username="caja1", full_name="Cajero Turno Matutino", role="cajero", hashed_password=get_password_hash("caja123")),
                User(username="reparto1", full_name="Repartidor Moto 1", role="repartidor", hashed_password=get_password_hash("moto123")),
            ])
            db.commit()

        if db.query(Product).count() == 0:
            products = [
                Product(sku="RES-01", name="Diezmillo de Res sin Hueso", category="res", unit="kg", price=198.0, cost=148.0, stock=42.5, min_stock=10.0),
                Product(sku="RES-02", name="Arrachera Marinada Premium", category="res", unit="kg", price=265.0, cost=195.0, stock=18.0, min_stock=8.0),
                Product(sku="RES-03", name="Bistec Pulpa Negra", category="res", unit="kg", price=215.0, cost=160.0, stock=25.0, min_stock=8.0),
                Product(sku="RES-04", name="Carne Molida Especial 90/10", category="res", unit="kg", price=168.0, cost=122.0, stock=30.0, min_stock=10.0),
                Product(sku="RES-05", name="Costilla Cargada para Asar", category="res", unit="kg", price=175.0, cost=130.0, stock=14.0, min_stock=6.0),
                Product(sku="RES-06", name="Chambarete con Hueso", category="res", unit="kg", price=138.0, cost=98.0, stock=20.0, min_stock=6.0),
                Product(sku="PUE-01", name="Chuleta Ahumada de Puerco", category="puerco", unit="kg", price=135.0, cost=95.0, stock=28.0, min_stock=8.0),
                Product(sku="PUE-02", name="Costilla Baby Back / St. Louis", category="puerco", unit="kg", price=162.0, cost=115.0, stock=19.5, min_stock=6.0),
                Product(sku="PUE-03", name="Maciza / Pierna sin Hueso", category="puerco", unit="kg", price=124.0, cost=88.0, stock=35.0, min_stock=10.0),
                Product(sku="PUE-04", name="Chicharrón Prensado / Carnudo", category="puerco", unit="kg", price=185.0, cost=135.0, stock=9.0, min_stock=4.0),
                Product(sku="PUE-05", name="Manteca de Puerco Pura (1 L)", category="puerco", unit="pza", price=68.0, cost=45.0, stock=24.0, min_stock=6.0),
                Product(sku="POL-01", name="Pechuga de Pollo sin Hueso", category="pollo", unit="kg", price=132.0, cost=94.0, stock=22.0, min_stock=8.0),
                Product(sku="POL-02", name="Pierna y Muslo Fresco", category="pollo", unit="kg", price=68.0, cost=46.0, stock=40.0, min_stock=12.0),
                Product(sku="POL-03", name="Alitas Naturales / Adobadas", category="pollo", unit="kg", price=98.0, cost=68.0, stock=16.0, min_stock=6.0),
                Product(sku="POL-04", name="Pollo Entero Fresco", category="pollo", unit="kg", price=74.0, cost=52.0, stock=15.0, min_stock=5.0),
                Product(sku="PRE-01", name="Pollo Asado Completo + Salsas", category="preparados", unit="pza", price=175.0, cost=98.0, stock=18.0, min_stock=5.0),
                Product(sku="PRE-02", name="Medio Pollo Asado", category="preparados", unit="pza", price=95.0, cost=52.0, stock=12.0, min_stock=4.0),
                Product(sku="PRE-03", name="Chorizo Casero Artesanal", category="preparados", unit="kg", price=138.0, cost=86.0, stock=15.5, min_stock=5.0),
                Product(sku="PRE-04", name="Longaniza Especial Yayis", category="preparados", unit="kg", price=142.0, cost=90.0, stock=11.0, min_stock=4.0),
                Product(sku="PRE-05", name="Carne al Pastor Preparada", category="preparados", unit="kg", price=154.0, cost=102.0, stock=14.0, min_stock=5.0),
                Product(sku="INS-01", name="Bolsa Carbón Vegetal Mezquite 3kg", category="insumos", unit="pza", price=65.0, cost=42.0, stock=30.0, min_stock=8.0),
                Product(sku="INS-02", name="Tortillas de Maíz Calientes (1kg)", category="insumos", unit="kg", price=24.0, cost=16.0, stock=25.0, min_stock=5.0),
                Product(sku="INS-03", name="Salsa Roja / Verde Casera 500ml", category="insumos", unit="pza", price=35.0, cost=15.0, stock=20.0, min_stock=5.0),
                Product(sku="INS-04", name="Refresco Familiar 2.5L", category="insumos", unit="pza", price=44.0, cost=32.0, stock=24.0, min_stock=6.0),
            ]
            db.add_all(products)
            db.commit()

        if db.query(Client).count() == 0:
            db.add_all([
                Client(name="Doña Rosa Martínez", alias="Doña Rosita de la esquina", phone="5512345678", address="Calle Hidalgo #42, Centro", birthday="1978-05-14", debt=320.0, notes="Le gusta el bistec delgado"),
                Client(name="Taquería El Paisa (Don Beto)", alias="El Paisa Tacos", phone="5598765432", address="Av. Juárez #118", birthday="1985-11-22", debt=1450.0, notes="Compra suadero y chorizo todos los viernes"),
                Client(name="Familia Gómez Hernández", alias="Los Gómez portón azul", phone="5544332211", address="Privada del Roble #9, Col. Jardines", birthday="1990-08-03", debt=0.0, notes="Piden pollo asado los domingos"),
            ])
            db.commit()

        if db.query(Supplier).count() == 0:
            today = datetime.now()
            db.add_all([
                Supplier(name="Rastro y Frigorífico del Norte", phone="5510203040", concept="Canal de Res y Diezmillo", amount=8450.0, due_date=(today + timedelta(days=1)).strftime("%Y-%m-%d"), paid=False),
                Supplier(name="Avícola San Juan", phone="5520304050", concept="Cajas de Pollo Entero y Pechuga", amount=4200.0, due_date=(today + timedelta(days=4)).strftime("%Y-%m-%d"), paid=False),
                Supplier(name="Porcícola El Bajío", phone="5530405060", concept="Pierna, Costilla y Manteca", amount=5600.0, due_date=(today + timedelta(days=10)).strftime("%Y-%m-%d"), paid=False),
                Supplier(name="CFE / Servicio Eléctrico Cuartos Fríos", phone="071", concept="Recibo Bimestral Refrigeración", amount=3890.0, due_date=(today + timedelta(days=14)).strftime("%Y-%m-%d"), paid=False),
            ])
            db.commit()
    finally:
        db.close()


seed_initial_data()


# ==============================================================================
# 5. INICIALIZACIÓN DE FASTAPI Y ARCHIVOS ESTÁTICOS
# ==============================================================================
app = FastAPI(title="Carnicería Yayis POS & ERP", version="2.4.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
def serve_frontend():
    return FileResponse("static/index.html")


# ==============================================================================
# 6. ENDPOINTS DE AUTENTICACIÓN Y GESTIÓN DE USUARIOS
# ==============================================================================
@app.post("/api/auth/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username, User.active == True).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Usuario o contraseña incorrectos")
    access_token = create_access_token(data={"sub": user.username, "role": user.role})
    log_audit(db, user.username, "INICIO_SESION", f"Rol: {user.role}")
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role,
        }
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
    uname = payload.username.strip().lower()
    if not uname or len(payload.password) < 4:
        raise HTTPException(status_code=400, detail="Usuario inválido o contraseña muy corta (mínimo 4 caracteres)")
    if db.query(User).filter(User.username == uname).first():
        raise HTTPException(status_code=400, detail="Ese nombre de usuario ya existe")
    if payload.role not in ("admin", "cajero", "repartidor"):
        raise HTTPException(status_code=400, detail="Rol no válido")
    user = User(
        username=uname,
        full_name=payload.full_name.strip(),
        role=payload.role,
        hashed_password=get_password_hash(payload.password),
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit(db, current_user.username, "CREAR_USUARIO", f"Usuario: {user.username} ({user.role})")
    return {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role, "active": user.active}


@app.put("/api/users/{user_id}")
def update_user(user_id: int, payload: UserUpdateSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if user.username == "admin" and not payload.active:
        raise HTTPException(status_code=400, detail="No puedes desactivar al administrador principal")
    user.full_name = payload.full_name.strip()
    if payload.role in ("admin", "cajero", "repartidor"):
        user.role = payload.role
    user.active = payload.active
    if payload.password and len(payload.password.strip()) >= 4:
        user.hashed_password = get_password_hash(payload.password.strip())
    db.commit()
    log_audit(db, current_user.username, "EDITAR_USUARIO", f"Usuario: {user.username} ({user.role}, activo={user.active})")
    return {"ok": True}


# ==============================================================================
# 7. ENDPOINTS DE PRODUCTOS E INVENTARIO + SUBIDA DE FOTOS PERSISTENTES
# ==============================================================================
@app.get("/api/products")
def list_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Product).filter(Product.active == True).order_by(Product.category, Product.name).all()


@app.post("/api/products")
def create_product(payload: ProductCreate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    existing = db.query(Product).filter(Product.sku == payload.sku.strip().upper()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Ya existe un producto con ese SKU")
    prod = Product(
        sku=payload.sku.strip().upper(),
        name=payload.name.strip(),
        category=payload.category,
        unit=payload.unit,
        price=payload.price,
        cost=payload.cost,
        stock=payload.stock,
        min_stock=payload.min_stock,
        image_url=payload.image_url or "",
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    log_audit(db, current_user.username, "CREAR_PRODUCTO", f"{prod.sku} - {prod.name} (${prod.price})")
    return prod


@app.put("/api/products/{product_id}")
def update_product(product_id: int, payload: ProductUpdate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(prod, key, value)
    db.commit()
    db.refresh(prod)
    log_audit(db, current_user.username, "EDITAR_PRODUCTO", f"{prod.sku} - {prod.name}")
    return prod


@app.post("/api/products/upload-image")
async def upload_product_image(file: UploadFile = File(...), current_user: User = Depends(require_admin)):
    content = await file.read()
    if len(content) > 6 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La imagen es demasiado pesada (máximo 6 MB)")
    mime = file.content_type or "image/jpeg"
    b64 = base64.b64encode(content).decode("utf-8")
    data_uri = f"data:{mime};base64,{b64}"
    return {"image_url": data_uri}


@app.post("/api/mermas")
def create_merma(payload: MermaCreate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = max(0.0, round(prod.stock - payload.quantity, 3))
    merma = Merma(
        product_id=prod.id,
        product_name=prod.name,
        quantity=payload.quantity,
        reason=payload.reason,
    )
    db.add(merma)
    db.commit()
    log_audit(db, current_user.username, "REGISTRO_MERMA", f"{prod.name}: -{payload.quantity} {prod.unit} ({payload.reason})")
    return {"ok": True, "new_stock": prod.stock}


@app.get("/api/mermas")
def list_mermas(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Merma).order_by(Merma.created_at.desc()).limit(50).all()


# ==============================================================================
# 8. ENDPOINTS DE CLIENTES Y FIADOS
# ==============================================================================
@app.get("/api/clients")
def list_clients(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Client).order_by(Client.name).all()


@app.post("/api/clients")
def create_client(payload: ClientCreate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = Client(
        name=payload.name.strip(),
        alias=(payload.alias or "").strip(),
        phone=payload.phone.strip(),
        address=(payload.address or "").strip(),
        birthday=payload.birthday or "",
        debt=payload.debt,
        notes=payload.notes or "",
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    log_audit(db, current_user.username, "NUEVO_CLIENTE", f"{client.name} ({client.phone})")
    return client


@app.put("/api/clients/{client_id}")
def update_client(client_id: int, payload: ClientCreate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    client.name = payload.name.strip()
    client.alias = (payload.alias or "").strip()
    client.phone = payload.phone.strip()
    client.address = (payload.address or "").strip()
    client.birthday = payload.birthday or ""
    client.debt = payload.debt
    client.notes = payload.notes or ""
    db.commit()
    db.refresh(client)
    return client


@app.post("/api/clients/{client_id}/pay-debt")
def pay_client_debt(client_id: int, payload: DebtPayment, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if payload.amount <= 0:
        raise HTTPException(status_code=400, detail="El abono debe ser mayor a $0")
    paid_val = min(client.debt, payload.amount)
    client.debt = round(max(0.0, client.debt - paid_val), 2)
    db.commit()
    log_audit(db, current_user.username, "ABONO_FIADO", f"{client.name} abonó ${paid_val:.2f} | Saldo: ${client.debt:.2f}")
    return {"ok": True, "paid": paid_val, "remaining_debt": client.debt}


@app.delete("/api/clients/{client_id}")
def delete_client(client_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if (client.debt or 0) > 0:
        raise HTTPException(status_code=400, detail=f"No se puede eliminar a {client.name} porque tiene un saldo fiado pendiente de ${client.debt:.2f}")
    client_name = client.name
    db.delete(client)
    db.commit()
    log_audit(db, current_user.username, "ELIMINAR_CLIENTE", f"Cliente eliminado: {client_name}")
    return {"ok": True}


# ==============================================================================
# 9. ENDPOINTS DE PROVEEDORES Y SEMÁFORO DE VENCIMIENTOS
# ==============================================================================
@app.get("/api/suppliers")
def list_suppliers(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Supplier).order_by(Supplier.paid.asc(), Supplier.due_date.asc()).all()


@app.post("/api/suppliers")
def create_supplier(payload: SupplierCreate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = Supplier(
        name=payload.name.strip(),
        phone=(payload.phone or "").strip(),
        concept=payload.concept.strip(),
        amount=payload.amount,
        due_date=payload.due_date,
        paid=False,
    )
    db.add(sup)
    db.commit()
    db.refresh(sup)
    log_audit(db, current_user.username, "NUEVO_PROVEEDOR_CXP", f"{sup.name} - ${sup.amount:.2f} (Vence {sup.due_date})")
    return sup


@app.put("/api/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, payload: SupplierUpdate, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    sup.name = payload.name.strip()
    sup.phone = (payload.phone or "").strip()
    sup.concept = payload.concept.strip()
    sup.amount = payload.amount
    sup.due_date = payload.due_date
    db.commit()
    db.refresh(sup)
    log_audit(db, current_user.username, "EDITAR_PROVEEDOR_CXP", f"{sup.name} - ${sup.amount:.2f} (Vence {sup.due_date})")
    return sup


@app.delete("/api/suppliers/{supplier_id}")
def delete_supplier(supplier_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    name_copy = sup.name
    db.delete(sup)
    db.commit()
    log_audit(db, current_user.username, "ELIMINAR_PROVEEDOR_CXP", f"Eliminado: {name_copy}")
    return {"ok": True}


@app.post("/api/suppliers/{supplier_id}/pay")
def pay_supplier(supplier_id: int, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    if sup.paid:
        raise HTTPException(status_code=400, detail="Esta cuenta ya fue liquidada")
    sup.paid = True
    sup.paid_at = datetime.now()
    db.add(Expense(
        concept=f"Pago Proveedor/Servicio: {sup.name} ({sup.concept})",
        category="Proveedores / Servicios",
        amount=sup.amount,
    ))
    db.commit()
    log_audit(db, current_user.username, "PAGO_PROVEEDOR", f"{sup.name} - ${sup.amount:.2f}")
    return {"ok": True}


# ==============================================================================
# 10. ENDPOINTS DE VENTAS POS (DESCUENTO STOCK + FIADOS + ENVÍOS + CANCELACIÓN)
# ==============================================================================
@app.post("/api/sales")
def create_sale(payload: SaleCreate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="El carrito está vacío")

    total = 0.0
    items_serialized = []
    for item in payload.items:
        line_total = round(item.price * item.qty, 2)
        total += line_total
        items_serialized.append(item.model_dump())

        prod = db.query(Product).filter(Product.id == item.product_id).first()
        if prod:
            prod.stock = round(max(0.0, prod.stock - item.qty), 3)

    total = round(total, 2)

    if payload.payment_method == "credito":
        if not payload.client_id:
            raise HTTPException(status_code=400, detail="Para venta Fiada debes seleccionar un cliente registrado")
        client = db.query(Client).filter(Client.id == payload.client_id).first()
        if not client:
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        client.debt = round(client.debt + total, 2)

    folio = f"YAY-{datetime.now().strftime('%y%m%d')}-{uuid.uuid4().hex[:4].upper()}"
    change_given = 0.0
    if payload.payment_method == "efectivo":
        received = payload.amount_received if payload.amount_received > 0 else total
        change_given = round(max(0.0, received - total), 2)
    else:
        received = total

    sale = Sale(
        folio=folio,
        client_id=payload.client_id,
        client_name=payload.client_name,
        payment_method=payload.payment_method,
        subtotal=total,
        total=total,
        amount_received=received,
        change_given=change_given,
        items_json=json.dumps(items_serialized, ensure_ascii=False),
        cashier_name=current_user.full_name,
        status="completada",
    )
    db.add(sale)

    delivery_obj = None
    if payload.create_delivery:
        code = f"ENV-{uuid.uuid4().hex[:4].upper()}"
        summary = ", ".join([f"{i.qty}{i.unit} {i.name}" for i in payload.items])
        pay_stat = "Pagado" if payload.payment_method in ("efectivo", "transferencia") else "Cobrar al entregar"
        delivery_obj = Delivery(
            code=code,
            sale_folio=folio,
            client_name=payload.client_name,
            phone=payload.delivery_phone or "Sin teléfono",
            address=payload.delivery_address or "Domicilio registrado",
            reference=payload.delivery_reference or "",
            driver=payload.delivery_driver or "Moto 1",
            payment_status=pay_stat,
            total=total,
            items_summary=summary,
            status="Pendiente",
        )
        db.add(delivery_obj)

    db.commit()
    db.refresh(sale)
    if delivery_obj:
        db.refresh(delivery_obj)

    log_audit(db, current_user.username, "VENTA_POS", f"Folio {folio} | ${total:.2f} ({payload.payment_method})")

    return {
        "id": sale.id,
        "folio": sale.folio,
        "client_name": sale.client_name,
        "payment_method": sale.payment_method,
        "total": sale.total,
        "amount_received": sale.amount_received,
        "change_given": sale.change_given,
        "items": items_serialized,
        "cashier_name": sale.cashier_name,
        "status": sale.status,
        "created_at": sale.created_at.isoformat(),
        "delivery_code": delivery_obj.code if delivery_obj else None,
    }


@app.get("/api/sales/today")
def list_today_sales(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    today_str = datetime.now().strftime("%Y-%m-%d")
    sales = db.query(Sale).order_by(Sale.created_at.desc()).limit(150).all()
    result = []
    for s in sales:
        if s.created_at and s.created_at.strftime("%Y-%m-%d") == today_str:
            result.append({
                "id": s.id,
                "folio": s.folio,
                "client_name": s.client_name,
                "payment_method": s.payment_method,
                "total": s.total,
                "amount_received": s.amount_received,
                "change_given": s.change_given,
                "items": json.loads(s.items_json or "[]"),
                "cashier_name": s.cashier_name,
                "status": s.status or "completada",
                "cancel_reason": s.cancel_reason or "",
                "cancelled_by": s.cancelled_by or "",
                "created_at": s.created_at.isoformat(),
            })
    return result


@app.post("/api/sales/{sale_id}/cancel")
def cancel_sale(sale_id: int, payload: SaleCancelSchema, current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    sale = db.query(Sale).filter(Sale.id == sale_id).first()
    if not sale:
        raise HTTPException(status_code=404, detail="Recibo no encontrado")
    if (sale.status or "completada") == "cancelada":
        raise HTTPException(status_code=400, detail="Este recibo ya fue cancelado previamente")

    # 1. Devolver stock al inventario
    items = json.loads(sale.items_json or "[]")
    for item in items:
        pid = item.get("product_id")
        qty = float(item.get("qty") or 0)
        if pid and qty > 0:
            prod = db.query(Product).filter(Product.id == pid).first()
            if prod:
                prod.stock = round(prod.stock + qty, 3)

    # 2. Si fue venta fiada (crédito), descontar la deuda al cliente
    if sale.payment_method == "credito" and sale.client_id:
        client = db.query(Client).filter(Client.id == sale.client_id).first()
        if client:
            client.debt = round(max(0.0, client.debt - sale.total), 2)

    # 3. Marcar ticket como cancelado
    reason_txt = (payload.reason or "Error de captura").strip()
    sale.status = "cancelada"
    sale.cancel_reason = reason_txt
    sale.cancelled_by = current_user.full_name
    sale.cancelled_at = datetime.now()

    db.commit()
    log_audit(db, current_user.username, "CANCELAR_RECIBO", f"Folio {sale.folio} (-${sale.total:.2f}) | Motivo: {reason_txt}")
    return {"ok": True, "folio": sale.folio}


# ==============================================================================
# 11. ENDPOINTS DE ENVÍOS A DOMICILIO Y LOGÍSTICA
# ==============================================================================
@app.get("/api/deliveries")
def list_deliveries(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Delivery).order_by(Delivery.created_at.desc()).limit(60).all()


@app.post("/api/deliveries")
def create_delivery(payload: DeliveryCreate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    code = f"ENV-{uuid.uuid4().hex[:4].upper()}"
    deliv = Delivery(
        code=code,
        sale_folio=(payload.sale_folio or "").strip(),
        client_name=payload.client_name.strip(),
        phone=payload.phone.strip(),
        address=payload.address.strip(),
        reference=(payload.reference or "").strip(),
        driver=payload.driver,
        payment_status=payload.payment_status,
        total=payload.total,
        items_summary=(payload.items_summary or "").strip(),
        status="Pendiente",
    )
    db.add(deliv)
    db.commit()
    db.refresh(deliv)
    log_audit(db, current_user.username, "CREAR_ENVIO", f"{code} -> {deliv.client_name} ({deliv.driver})")
    return deliv


@app.put("/api/deliveries/{delivery_id}/status")
def update_delivery_status(delivery_id: int, payload: DeliveryStatusUpdate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    deliv = db.query(Delivery).filter(Delivery.id == delivery_id).first()
    if not deliv:
        raise HTTPException(status_code=404, detail="Envío no encontrado")
    deliv.status = payload.status
    if payload.status == "En Camino" and not deliv.transit_at:
        deliv.transit_at = datetime.now()
    if payload.status == "Entregado" and not deliv.delivered_at:
        deliv.delivered_at = datetime.now()
    db.commit()
    log_audit(db, current_user.username, "ESTADO_ENVIO", f"{deliv.code} -> {payload.status}")
    return {"ok": True}


# ==============================================================================
# 11B. ENDPOINTS DE GASTOS, CORTE DE CAJA Y REPORTE REMOTO EJECUTIVO
# ==============================================================================
@app.get("/api/expenses")
def list_expenses(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Expense).order_by(Expense.created_at.desc()).limit(60).all()


@app.post("/api/expenses")
def create_expense(payload: ExpenseCreate, current_user: User = Depends(require_pos_or_admin), db: Session = Depends(get_db)):
    exp = Expense(
        concept=payload.concept.strip(),
        category=payload.category,
        amount=payload.amount,
    )
    db.add(exp)
    db.commit()
    db.refresh(exp)
    log_audit(db, current_user.username, "GASTO_MENOR", f"{exp.concept}: -${exp.amount:.2f}")
    return exp


def _compute_day_cash_metrics(db: Session, start_date: str, end_date: Optional[str] = None, initial_fund: float = 1500.0):
    if not end_date or end_date < start_date:
        end_date = start_date

    all_sales = db.query(Sale).all()
    day_sales = [
        s for s in all_sales
        if s.created_at
        and start_date <= s.created_at.strftime("%Y-%m-%d") <= end_date
        and (s.status or "completada") != "cancelada"
    ]

    all_expenses = db.query(Expense).all()
    day_expenses = [
        e for e in all_expenses
        if e.created_at and start_date <= e.created_at.strftime("%Y-%m-%d") <= end_date
    ]

    cash_sales = round(sum(s.total for s in day_sales if s.payment_method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in day_sales if s.payment_method == "transferencia"), 2)
    credit_sales = round(sum(s.total for s in day_sales if s.payment_method == "credito"), 2)
    total_expenses = round(sum(e.amount for e in day_expenses), 2)
    expected_cash = round(initial_fund + cash_sales - total_expenses, 2)

    return {
        "date_str": start_date,
        "end_date_str": end_date,
        "is_range": start_date != end_date,
        "tickets_count": len(day_sales),
        "initial_fund": round(initial_fund, 2),
        "total_cash_sales": cash_sales,
        "total_transfer_sales": transfer_sales,
        "total_credit_sales": credit_sales,
        "total_sales": round(cash_sales + transfer_sales + credit_sales, 2),
        "total_expenses": total_expenses,
        "expected_cash": expected_cash,
    }


@app.get("/api/cash-register")
def get_cash_register(
    date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
    initial_fund: float = 1500.0,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    target_start = date_str or datetime.now().strftime("%Y-%m-%d")
    target_end = end_date_str or target_start
    if target_end < target_start:
        target_end = target_start
    metrics = _compute_day_cash_metrics(db, target_start, target_end, initial_fund)
    last_closing = db.query(CashClosing).filter(CashClosing.date_str == target_end).order_by(CashClosing.id.desc()).first()
    metrics["last_closing"] = {
        "declared_cash": last_closing.declared_cash,
        "difference": last_closing.difference,
        "closed_by": last_closing.closed_by,
        "closed_at": last_closing.closed_at.isoformat(),
    } if last_closing else None
    return metrics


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
        declared_cash=payload.declared_cash,
        difference=diff,
        closed_by=current_user.full_name,
    )
    db.add(closing)
    db.commit()
    db.refresh(closing)
    log_audit(db, current_user.username, "CORTE_Z_CAJA", f"Fecha {payload.date_str} | Esperado: ${metrics['expected_cash']:.2f} | Declarado: ${payload.declared_cash:.2f} | Dif: ${diff:.2f}")
    return {
        "id": closing.id,
        "date_str": closing.date_str,
        "tickets_count": metrics["tickets_count"],
        "initial_fund": closing.initial_fund,
        "total_cash_sales": closing.total_cash_sales,
        "total_transfer_sales": closing.total_transfer_sales,
        "total_credit_sales": closing.total_credit_sales,
        "total_sales": metrics["total_sales"],
        "total_expenses": closing.total_expenses,
        "expected_cash": closing.expected_cash,
        "declared_cash": closing.declared_cash,
        "difference": closing.difference,
        "closed_by": closing.closed_by,
        "closed_at": closing.closed_at.isoformat(),
    }


@app.get("/api/reports/executive")
def executive_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    today_str = datetime.now().strftime("%Y-%m-%d")
    s_date = start_date or today_str
    e_date = end_date or today_str

    all_sales = db.query(Sale).order_by(Sale.created_at.desc()).all()
    filtered_sales = [
        s for s in all_sales
        if s.created_at and s_date <= s.created_at.strftime("%Y-%m-%d") <= e_date
    ]
    active_sales = [s for s in filtered_sales if (s.status or "completada") != "cancelada"]

    all_expenses = db.query(Expense).order_by(Expense.created_at.desc()).all()
    filtered_expenses = [
        e for e in all_expenses
        if e.created_at and s_date <= e.created_at.strftime("%Y-%m-%d") <= e_date
    ]

    all_mermas = db.query(Merma).order_by(Merma.created_at.desc()).all()
    filtered_mermas = [
        m for m in all_mermas
        if m.created_at and s_date <= m.created_at.strftime("%Y-%m-%d") <= e_date
    ]

    all_deliveries = db.query(Delivery).order_by(Delivery.created_at.desc()).all()
    filtered_deliveries = [
        d for d in all_deliveries
        if d.created_at and s_date <= d.created_at.strftime("%Y-%m-%d") <= e_date
    ]

    total_sales_amt = round(sum(s.total for s in active_sales), 2)
    cash_amt = round(sum(s.total for s in active_sales if s.payment_method == "efectivo"), 2)
    transfer_amt = round(sum(s.total for s in active_sales if s.payment_method == "transferencia"), 2)
    credit_amt = round(sum(s.total for s in active_sales if s.payment_method == "credito"), 2)
    expenses_amt = round(sum(e.amount for e in filtered_expenses), 2)
    net_utility = round(total_sales_amt - expenses_amt, 2)

    clients = db.query(Client).all()
    total_receivable = round(sum(c.debt for c in clients), 2)

    suppliers = db.query(Supplier).filter(Supplier.paid == False).all()
    total_payable = round(sum(sup.amount for sup in suppliers), 2)

    products = db.query(Product).filter(Product.active == True).all()
    inventory_cost_val = round(sum(p.stock * p.cost for p in products), 2)
    inventory_retail_val = round(sum(p.stock * p.price for p in products), 2)
    low_stock_items = [
        {
            "sku": p.sku,
            "name": p.name,
            "stock": p.stock,
            "min_stock": p.min_stock,
            "unit": p.unit,
        }
        for p in products if p.stock <= p.min_stock
    ]

    return {
        "start_date": s_date,
        "end_date": e_date,
        "summary": {
            "total_sales": total_sales_amt,
            "tickets_count": len(active_sales),
            "cash_sales": cash_amt,
            "transfer_sales": transfer_amt,
            "credit_sales": credit_amt,
            "total_expenses": expenses_amt,
            "net_utility": net_utility,
            "total_receivable": total_receivable,
            "total_payable": total_payable,
            "inventory_cost_value": inventory_cost_val,
            "inventory_retail_value": inventory_retail_val,
            "deliveries_count": len(filtered_deliveries),
            "mermas_count": len(filtered_mermas),
        },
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
                "items": json.loads(s.items_json or "[]"),
                "created_at": s.created_at.isoformat(),
            }
            for s in filtered_sales
        ],
        "expenses": [
            {
                "concept": e.concept,
                "category": e.category,
                "amount": e.amount,
                "created_at": e.created_at.isoformat(),
            }
            for e in filtered_expenses
        ],
        "mermas": [
            {
                "product_name": m.product_name,
                "quantity": m.quantity,
                "reason": m.reason,
                "created_at": m.created_at.isoformat(),
            }
            for m in filtered_mermas
        ],
        "deliveries": [
            {
                "code": d.code,
                "sale_folio": d.sale_folio,
                "client_name": d.client_name,
                "driver": d.driver,
                "status": d.status,
                "total": d.total,
                "created_at": d.created_at.isoformat(),
            }
            for d in filtered_deliveries
        ],
        "low_stock": low_stock_items,
    }


@app.get("/api/audit-logs")
def get_audit_logs(current_user: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(50).all()
    return [
        {
            "id": l.id,
            "username": l.username,
            "action": l.action,
            "detail": l.detail,
            "created_at": l.created_at.isoformat(),
        }
        for l in logs
    ]


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
