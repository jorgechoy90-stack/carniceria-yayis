"""
====================================================================
CARNICERÍA YAYIS - BACKEND PROFESIONAL EN PYTHON (FASTAPI + SQLITE)
====================================================================
Incluye:
- Base de datos SQLite persistente (yayis.db)
- Control de Usuarios, Contraseñas Encriptadas y Roles (Admin, Cajero, Reparto)
- Gestión de Inventario (Altas, Bajas, Modificaciones, Mermas)
- Registro de Ventas, Clientes Fiados, Proveedores, Servicios Fijos y Envíos
"""

import os
from datetime import datetime, timedelta
from typing import List, Optional
import shutil
import uuid

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt

# ------------------------------------------------------------------
# 1. CONFIGURACIÓN GENERAL Y SEGURIDAD
# ------------------------------------------------------------------
SECRET_KEY = "yayis_super_secreto_cambiar_en_produccion_2026"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 720  # 12 horas de turno activo

DATABASE_URL = "sqlite:///./yayis.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")

app = FastAPI(title="Carnicería Yayis - Sistema Integral", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ------------------------------------------------------------------
# 2. MODELOS DE BASE DE DATOS (TABLAS EN SQLITE)
# ------------------------------------------------------------------
class UserDB(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="cajero")  # 'admin', 'cajero', 'reparto'
    is_active = Column(Boolean, default=True)

class ProductDB(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)  # res_puerco, pollo, verduras, abarrotes
    unit = Column(String, default="kg")        # kg, pza
    price = Column(Float, nullable=False)
    cost = Column(Float, nullable=False)
    stock = Column(Float, default=0.0)
    min_stock = Column(Float, default=5.0)
    emoji = Column(String, default="🥩")
    image_url = Column(String, default="")

class ClientDB(Base):
    __tablename__ = "clients"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, default="")
    birthday = Column(String, default="")
    debt = Column(Float, default=0.0)

class SupplierDB(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    product = Column(String, nullable=False)
    phone = Column(String, default="")
    debt = Column(Float, default=0.0)
    due_date = Column(String, default="Por definir")

class RecurringBillDB(Base):
    __tablename__ = "recurring_bills"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    service_num = Column(String, default="")
    amount = Column(Float, nullable=False)
    due_date = Column(String, nullable=False)
    status = Column(String, default="green")  # green, yellow, red

class SaleDB(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True, index=True)
    ticket_code = Column(String, unique=True, index=True)
    total = Column(Float, nullable=False)
    method = Column(String, nullable=False)    # efectivo, transferencia, credito
    client_name = Column(String, default="Mostrador")
    cashier_username = Column(String)
    items_summary = Column(String)
    created_at = Column(DateTime, default=datetime.now)

class DeliveryDB(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    order_code = Column(String, unique=True)
    client_name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, nullable=False)
    items = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    pay_with = Column(Float, default=0.0)
    status = Column(String, default="prep")    # prep, transit, done
    driver = Column(String, default="Por Asignar")
    created_at = Column(DateTime, default=datetime.now)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)

class ExpenseDB(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    concept = Column(String, nullable=False)
    category = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    person = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.now)

class MermaDB(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    product_name = Column(String, nullable=False)
    quantity = Column(Float, nullable=False)
    unit = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    cost_impact = Column(Float, nullable=False)
    notes = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

class CashRegisterSessionDB(Base):
    __tablename__ = "cash_sessions"
    id = Column(Integer, primary_key=True, index=True)
    session_date = Column(String, unique=True, index=True, nullable=False)  # YYYY-MM-DD
    opening_cash = Column(Float, default=0.0)
    opened_by = Column(String, default="")
    opened_at = Column(DateTime, default=datetime.now)
    status = Column(String, default="open")  # 'open' o 'closed'
    expected_cash = Column(Float, default=0.0)
    counted_cash = Column(Float, nullable=True)
    difference = Column(Float, default=0.0)
    total_cash_sales = Column(Float, default=0.0)
    total_transfer_sales = Column(Float, default=0.0)
    total_credit_sales = Column(Float, default=0.0)
    total_expenses = Column(Float, default=0.0)
    closed_by = Column(String, default="")
    closed_at = Column(DateTime, nullable=True)
    notes = Column(String, default="")

# Crear todas las tablas automáticamente en yayis.db
Base.metadata.create_all(bind=engine)

# Migración automática segura (agrega columnas nuevas sin borrar tus datos)
def ensure_schema_updates():
    with engine.begin() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(products)"))]
        if "image_url" not in cols:
            conn.execute(text("ALTER TABLE products ADD COLUMN image_url VARCHAR DEFAULT ''"))
        deliv_cols = [row[1] for row in conn.execute(text("PRAGMA table_info(deliveries)"))]
        if "pay_with" not in deliv_cols:
            conn.execute(text("ALTER TABLE deliveries ADD COLUMN pay_with FLOAT DEFAULT 0.0"))
        if "transit_at" not in deliv_cols:
            conn.execute(text("ALTER TABLE deliveries ADD COLUMN transit_at DATETIME"))
        if "delivered_at" not in deliv_cols:
            conn.execute(text("ALTER TABLE deliveries ADD COLUMN delivered_at DATETIME"))

ensure_schema_updates()

# ------------------------------------------------------------------
# 3. ESQUEMAS DE VALIDACIÓN DE DATOS (PYDANTIC)
# ------------------------------------------------------------------
class UserCreate(BaseModel):
    username: str
    full_name: str
    password: str
    role: str = "cajero"

class ProductCreate(BaseModel):
    name: str
    category: str
    unit: str
    price: float
    cost: float
    stock: float
    min_stock: float = 5.0
    emoji: str = "🥩"
    image_url: str = ""

class ClientCreate(BaseModel):
    name: str
    phone: str
    address: str = ""
    birthday: str = ""
    debt: Optional[float] = None

class SupplierCreate(BaseModel):
    name: str
    product: str
    phone: str = ""
    debt: float = 0.0
    due_date: str = "Por definir"

class RecurringBillCreate(BaseModel):
    name: str
    service_num: str = ""
    amount: float
    due_date: str
    status: str = "green"

class UserPasswordUpdate(BaseModel):
    new_password: str

class SaleCreate(BaseModel):
    total: float
    method: str
    client_id: Optional[int] = None
    client_name: str = "Mostrador"
    items: List[dict]

class DeliveryCreate(BaseModel):
    client_name: str
    phone: str
    address: str
    items: str
    amount: float
    pay_with: float = 0.0
    driver: str = "Por Asignar"

class MermaCreate(BaseModel):
    product_id: int
    quantity: float
    reason: str
    notes: str = ""

class ExpenseCreate(BaseModel):
    concept: str
    category: str
    amount: float
    person: str

class CashOpenCreate(BaseModel):
    session_date: Optional[str] = None
    opening_cash: float
    notes: str = ""

class CashCloseCreate(BaseModel):
    session_date: Optional[str] = None
    counted_cash: float
    notes: str = ""

# ------------------------------------------------------------------
# 4. FUNCIONES DE UTILIDAD, AUTENTICACIÓN Y DATOS INICIALES
# ------------------------------------------------------------------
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

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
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
    user = db.query(UserDB).filter(UserDB.username == username).first()
    if user is None or not user.is_active:
        raise credentials_exception
    return user

def require_admin(current_user: UserDB = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permiso denegado: Se requiere nivel Administrador (Dueño)"
        )
    return current_user

# Semilla inicial: Crea usuarios y productos base si yayis.db está vacía
def seed_initial_data():
    db = SessionLocal()
    try:
        if db.query(UserDB).count() == 0:
            users = [
                UserDB(username="admin", full_name="Dueño Carnicería Yayis", hashed_password=get_password_hash("yayis2026"), role="admin"),
                UserDB(username="caja1", full_name="Cajero Mostrador 1", hashed_password=get_password_hash("caja123"), role="cajero"),
                UserDB(username="reparto1", full_name="Carlos Reparto y Tablajería", hashed_password=get_password_hash("moto123"), role="reparto"),
            ]
            db.add_all(users)

        if db.query(ProductDB).count() == 0:
            products = [
                ProductDB(name="Bistec de Res Selecto", category="res_puerco", unit="kg", price=198.0, cost=145.0, stock=34.5, emoji="🥩"),
                ProductDB(name="Costilla de Res para Caldo", category="res_puerco", unit="kg", price=135.0, cost=95.0, stock=22.1, emoji="🍖"),
                ProductDB(name="Chuleta Ahumada de Puerco", category="res_puerco", unit="kg", price=128.0, cost=89.0, stock=26.8, emoji="🥓"),
                ProductDB(name="Pollo Asado Yayis (Entero)", category="pollo", unit="pza", price=175.0, cost=105.0, stock=18.0, emoji="🍗"),
                ProductDB(name="Pollo Entero Fresco (Limpio)", category="pollo", unit="kg", price=68.0, cost=48.0, stock=52.0, emoji="🐔"),
                ProductDB(name="Aguacate Hass", category="verduras", unit="kg", price=78.0, cost=52.0, stock=14.2, emoji="🥑"),
                ProductDB(name="Manteca de Cerdo Pura (1L)", category="abarrotes", unit="kg", price=55.0, cost=36.0, stock=16.0, emoji="🥣"),
                ProductDB(name="Tortilla Calientita (1 Kg)", category="abarrotes", unit="kg", price=24.0, cost=19.0, stock=40.0, emoji="🫓"),
                ProductDB(name="Coca Cola 2.5 Litros", category="abarrotes", unit="pza", price=44.0, cost=36.0, stock=24.0, emoji="🥤"),
            ]
            db.add_all(products)

        if db.query(SupplierDB).count() == 0:
            suppliers = [
                SupplierDB(name="Rastro Frigorífico Los Altos", product="Canales de Res y Cerdo", phone="9611112233", debt=12400.0, due_date="Viernes"),
                SupplierDB(name="Granjas Avícolas del Sur", product="Pollo Fresco", phone="9614445566", debt=3200.0, due_date="Miércoles"),
                SupplierDB(name="Distribuidora Central", product="Verduras, Manteca y Especias", phone="9617778899", debt=0.0, due_date="Al corriente"),
            ]
            db.add_all(suppliers)

        if db.query(RecurringBillDB).count() == 0:
            bills = [
                RecurringBillDB(name="Luz CFE (Enfriadores)", service_num="RPU-449081290", amount=4850.0, due_date="2026-12-03", status="yellow"),
                RecurringBillDB(name="Renta Local Carnicería", service_num="Arrendador: Don Javier", amount=6500.0, due_date="2026-12-15", status="green"),
                RecurringBillDB(name="Agua Potable SMAPA", service_num="Contrato 8921-A", amount=480.0, due_date="2026-12-20", status="green"),
                RecurringBillDB(name="Internet Fibra Caja", service_num="Línea 961-614-2200", amount=499.0, due_date="2026-11-28", status="red"),
            ]
            db.add_all(bills)

        db.commit()
    finally:
        db.close()

seed_initial_data()

# ------------------------------------------------------------------
# 5. RUTAS DE AUTENTICACIÓN Y GESTIÓN DE USUARIOS
# ------------------------------------------------------------------
@app.post("/api/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(UserDB).filter(UserDB.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Usuario o contraseña incorrectos")
    
    access_token = create_access_token(data={"sub": user.username, "role": user.role})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role
        }
    }

@app.get("/api/me")
def read_users_me(current_user: UserDB = Depends(get_current_user)):
    return {
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role
    }

@app.get("/api/users")
def list_users(db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    users = db.query(UserDB).all()
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "is_active": u.is_active} for u in users]

@app.post("/api/users")
def create_user(user_data: UserCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    if db.query(UserDB).filter(UserDB.username == user_data.username).first():
        raise HTTPException(status_code=400, detail="El nombre de usuario ya existe")
    new_user = UserDB(
        username=user_data.username,
        full_name=user_data.full_name,
        hashed_password=get_password_hash(user_data.password),
        role=user_data.role
    )
    db.add(new_user)
    db.commit()
    return {"message": f"Usuario '{user_data.username}' creado exitosamente con nivel '{user_data.role}'"}

@app.patch("/api/users/{user_id}/password")
def change_user_password(user_id: int, data: UserPasswordUpdate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    user.hashed_password = get_password_hash(data.new_password)
    db.commit()
    return {"message": "Contraseña actualizada"}

@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if user.username == "admin":
        raise HTTPException(status_code=400, detail="No puedes eliminar la cuenta principal admin")
    db.delete(user)
    db.commit()
    return {"message": "Usuario eliminado"}

# ------------------------------------------------------------------
# 6. RUTAS DE INVENTARIO (ALTAS, BAJAS, MODIFICACIONES Y MERMAS)
# ------------------------------------------------------------------
@app.get("/api/products")
def get_products(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    products = db.query(ProductDB).all()
    result = []
    for p in products:
        item = {
            "id": p.id, "name": p.name, "category": p.category,
            "unit": p.unit, "price": p.price, "stock": p.stock,
            "min_stock": p.min_stock, "emoji": p.emoji,
            "image_url": p.image_url or "",
            "cost": p.cost if user.role == "admin" else 0.0
        }
        result.append(item)
    return result

@app.post("/api/products/upload-image")
async def upload_product_image(file: UploadFile = File(...), admin: UserDB = Depends(require_admin)):
    os.makedirs("static/uploads", exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in [".jpg", ".jpeg", ".png", ".webp"]:
        ext = ".jpg"
    filename = f"prod_{uuid.uuid4().hex[:10]}{ext}"
    filepath = os.path.join("static", "uploads", filename)
    with open(filepath, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    return {"image_url": f"/static/uploads/{filename}"}

@app.post("/api/products")
def create_product(prod: ProductCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    new_prod = ProductDB(**prod.model_dump())
    db.add(new_prod)
    db.commit()
    db.refresh(new_prod)
    return new_prod

@app.put("/api/products/{product_id}")
def update_product(product_id: int, prod: ProductCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_prod = db.query(ProductDB).filter(ProductDB.id == product_id).first()
    if not db_prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    for key, value in prod.model_dump().items():
        setattr(db_prod, key, value)
    db.commit()
    return db_prod

@app.delete("/api/products/{product_id}")
def delete_product(product_id: int, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_prod = db.query(ProductDB).filter(ProductDB.id == product_id).first()
    if not db_prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    db.delete(db_prod)
    db.commit()
    return {"message": "Producto eliminado del inventario"}

@app.post("/api/mermas")
def register_merma(merma: MermaCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    prod = db.query(ProductDB).filter(ProductDB.id == merma.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = max(0.0, prod.stock - merma.quantity)
    impact = merma.quantity * prod.cost
    new_merma = MermaDB(
        product_name=prod.name, quantity=merma.quantity, unit=prod.unit,
        reason=merma.reason, cost_impact=impact, notes=merma.notes
    )
    db.add(new_merma)
    db.commit()
    return {"message": "Merma registrada", "cost_impact": impact}

# ------------------------------------------------------------------
# 7. RUTAS DE VENTAS, CLIENTES Y ENVÍOS A DOMICILIO
# ------------------------------------------------------------------
@app.post("/api/sales")
def register_sale(sale: SaleCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    if user.role == "reparto":
        raise HTTPException(status_code=403, detail="Tu usuario no tiene permisos para cobrar en caja")

    for item in sale.items:
        prod = db.query(ProductDB).filter(ProductDB.id == item["id"]).first()
        if not prod:
            raise HTTPException(status_code=404, detail=f"Producto '{item.get('name', '')}' no encontrado")
        qty_requested = float(item["quantity"])
        if prod.stock <= 0 or qty_requested > prod.stock + 0.0001:
            raise HTTPException(
                status_code=400,
                detail=f"Sin stock suficiente de '{prod.name}' (Disponible: {prod.stock} {prod.unit})"
            )

    summary_list = []
    for item in sale.items:
        prod = db.query(ProductDB).filter(ProductDB.id == item["id"]).first()
        if prod:
            prod.stock = max(0.0, prod.stock - float(item["quantity"]))
        summary_list.append(f"{item['quantity']} {item['unit']} {item['name']}")

    if sale.method == "credito" and sale.client_id:
        client = db.query(ClientDB).filter(ClientDB.id == sale.client_id).first()
        if client:
            client.debt += sale.total

    updated_client_debt = None
    if sale.client_id:
        c_obj = db.query(ClientDB).filter(ClientDB.id == sale.client_id).first()
        if c_obj:
            updated_client_debt = c_obj.debt

    count = db.query(SaleDB).count()
    ticket_code = f"TK-{1001 + count}"
    new_sale = SaleDB(
        ticket_code=ticket_code,
        total=sale.total,
        method=sale.method,
        client_name=sale.client_name,
        cashier_username=user.username,
        items_summary=", ".join(summary_list)
    )
    db.add(new_sale)
    db.commit()
    return {
        "ticket_code": ticket_code,
        "total": sale.total,
        "status": "completed",
        "client_debt": updated_client_debt
    }

@app.get("/api/clients")
def get_clients(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    return db.query(ClientDB).all()

@app.post("/api/clients")
def create_client(client: ClientCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    data = client.model_dump(exclude_none=True)
    new_c = ClientDB(**data)
    db.add(new_c)
    db.commit()
    db.refresh(new_c)
    return new_c

@app.put("/api/clients/{client_id}")
def update_client(client_id: int, client: ClientCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    db_client = db.query(ClientDB).filter(ClientDB.id == client_id).first()
    if not db_client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    db_client.name = client.name
    db_client.phone = client.phone
    db_client.address = client.address
    db_client.birthday = client.birthday
    if client.debt is not None:
        db_client.debt = max(0.0, client.debt)
    db.commit()
    db.refresh(db_client)
    return db_client

@app.delete("/api/clients/{client_id}")
def delete_client(client_id: int, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    db_client = db.query(ClientDB).filter(ClientDB.id == client_id).first()
    if not db_client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    db.delete(db_client)
    db.commit()
    return {"message": "Cliente eliminado"}

@app.post("/api/clients/{client_id}/pay")
def pay_client_debt(client_id: int, amount: float, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    client = db.query(ClientDB).filter(ClientDB.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    client.debt = max(0.0, client.debt - amount)
    db.commit()
    return {"message": "Abono registrado", "new_debt": client.debt}

# ------------------------------------------------------------------
# 7B. PROVEEDORES, GASTOS, SERVICIOS FIJOS Y REPORTE EJECUTIVO
# ------------------------------------------------------------------
@app.get("/api/suppliers")
def get_suppliers(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    return db.query(SupplierDB).all()

@app.post("/api/suppliers")
def create_supplier(sup: SupplierCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    new_s = SupplierDB(**sup.model_dump())
    db.add(new_s)
    db.commit()
    db.refresh(new_s)
    return new_s

@app.put("/api/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, sup: SupplierCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_sup = db.query(SupplierDB).filter(SupplierDB.id == supplier_id).first()
    if not db_sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    for key, value in sup.model_dump().items():
        setattr(db_sup, key, value)
    db.commit()
    db.refresh(db_sup)
    return db_sup

@app.delete("/api/suppliers/{supplier_id}")
def delete_supplier(supplier_id: int, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_sup = db.query(SupplierDB).filter(SupplierDB.id == supplier_id).first()
    if not db_sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    db.delete(db_sup)
    db.commit()
    return {"message": "Proveedor eliminado"}

@app.post("/api/suppliers/{supplier_id}/pay")
def pay_supplier(supplier_id: int, amount: float, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    sup = db.query(SupplierDB).filter(SupplierDB.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    paid_amount = min(sup.debt, amount) if sup.debt > 0 else amount
    sup.debt = max(0.0, sup.debt - amount)
    status_label = "Liquidación" if sup.debt == 0 else "Abono"
    if sup.debt == 0:
        sup.due_date = "Al corriente"
    exp = ExpenseDB(
        concept=f"{status_label} Proveedor: {sup.name}",
        category="Proveedores",
        amount=paid_amount,
        person=admin.full_name
    )
    db.add(exp)
    db.commit()
    return sup

@app.post("/api/suppliers/{supplier_id}/charge")
def charge_supplier(supplier_id: int, amount: float, due_date: Optional[str] = None, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    sup = db.query(SupplierDB).filter(SupplierDB.id == supplier_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    sup.debt = (sup.debt or 0.0) + amount
    if due_date is not None and due_date.strip():
        sup.due_date = due_date.strip()
    db.commit()
    db.refresh(sup)
    return sup

@app.get("/api/bills")
def get_bills(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    return db.query(RecurringBillDB).all()

@app.post("/api/bills")
def create_bill(bill: RecurringBillCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    new_b = RecurringBillDB(**bill.model_dump())
    db.add(new_b)
    db.commit()
    db.refresh(new_b)
    return new_b

@app.put("/api/bills/{bill_id}")
def update_bill(bill_id: int, bill: RecurringBillCreate, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_bill = db.query(RecurringBillDB).filter(RecurringBillDB.id == bill_id).first()
    if not db_bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    for key, value in bill.model_dump().items():
        setattr(db_bill, key, value)
    db.commit()
    db.refresh(db_bill)
    return db_bill

@app.delete("/api/bills/{bill_id}")
def delete_bill(bill_id: int, db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    db_bill = db.query(RecurringBillDB).filter(RecurringBillDB.id == bill_id).first()
    if not db_bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    db.delete(db_bill)
    db.commit()
    return {"message": "Servicio fijo eliminado"}

@app.post("/api/bills/{bill_id}/pay")
def pay_bill(bill_id: int, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    bill = db.query(RecurringBillDB).filter(RecurringBillDB.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    bill.status = "green"
    try:
        current_dt = datetime.strptime(bill.due_date, "%Y-%m-%d")
        next_month = current_dt + timedelta(days=30)
        bill.due_date = next_month.strftime("%Y-%m-%d")
    except Exception:
        bill.due_date = (datetime.now() + timedelta(days=30)).strftime("%Y-%m-%d")
    exp = ExpenseDB(concept=f"Pago Servicio: {bill.name}", category="Servicios Fijos", amount=bill.amount, person=user.full_name)
    db.add(exp)
    db.commit()
    return {"message": "Servicio pagado y descontado de caja"}

@app.get("/api/expenses")
def get_expenses(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    return db.query(ExpenseDB).order_by(ExpenseDB.id.desc()).limit(200).all()

@app.post("/api/expenses")
def create_expense(exp: ExpenseCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    new_e = ExpenseDB(**exp.model_dump())
    db.add(new_e)
    db.commit()
    db.refresh(new_e)
    return new_e

def calculate_day_cash_metrics(db: Session, target_date_str: str):
    sales = db.query(SaleDB).all()
    expenses = db.query(ExpenseDB).all()

    day_sales = [
        s for s in sales
        if s.created_at and s.created_at.strftime("%Y-%m-%d") == target_date_str
    ]
    day_expenses = [
        e for e in expenses
        if e.created_at and e.created_at.strftime("%Y-%m-%d") == target_date_str
    ]

    cash_sales = sum(s.total for s in day_sales if s.method == "efectivo")
    transfer_sales = sum(s.total for s in day_sales if s.method == "transferencia")
    credit_sales = sum(s.total for s in day_sales if s.method == "credito")
    expenses_total = sum(e.amount for e in day_expenses)

    return {
        "cash_sales": round(cash_sales, 2),
        "transfer_sales": round(transfer_sales, 2),
        "credit_sales": round(credit_sales, 2),
        "expenses_total": round(expenses_total, 2),
        "tickets_count": len(day_sales)
    }

@app.get("/api/cash-register/status")
def get_cash_register_status(date: Optional[str] = None, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    target_date = date or datetime.now().strftime("%Y-%m-%d")
    metrics = calculate_day_cash_metrics(db, target_date)
    session_obj = db.query(CashRegisterSessionDB).filter(CashRegisterSessionDB.session_date == target_date).first()
    history = db.query(CashRegisterSessionDB).order_by(CashRegisterSessionDB.session_date.desc()).limit(30).all()

    opening_cash = session_obj.opening_cash if session_obj else 0.0
    expected_cash = round(opening_cash + metrics["cash_sales"] - metrics["expenses_total"], 2)

    return {
        "date": target_date,
        "session": {
            "id": session_obj.id,
            "session_date": session_obj.session_date,
            "opening_cash": session_obj.opening_cash,
            "opened_by": session_obj.opened_by,
            "opened_at": session_obj.opened_at.isoformat() if session_obj.opened_at else None,
            "status": session_obj.status,
            "expected_cash": session_obj.expected_cash if session_obj.status == "closed" else expected_cash,
            "counted_cash": session_obj.counted_cash,
            "difference": session_obj.difference,
            "closed_by": session_obj.closed_by,
            "closed_at": session_obj.closed_at.isoformat() if session_obj.closed_at else None,
            "notes": session_obj.notes or ""
        } if session_obj else None,
        "metrics": metrics,
        "expected_cash": expected_cash,
        "history": [
            {
                "id": h.id,
                "session_date": h.session_date,
                "opening_cash": h.opening_cash,
                "expected_cash": h.expected_cash,
                "counted_cash": h.counted_cash,
                "difference": h.difference,
                "status": h.status,
                "opened_by": h.opened_by,
                "closed_by": h.closed_by,
                "total_cash_sales": h.total_cash_sales,
                "total_transfer_sales": h.total_transfer_sales,
                "total_credit_sales": h.total_credit_sales,
                "total_expenses": h.total_expenses,
                "notes": h.notes or ""
            }
            for h in history
        ]
    }

@app.post("/api/cash-register/open")
def open_cash_register(data: CashOpenCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    target_date = data.session_date or datetime.now().strftime("%Y-%m-%d")
    if data.opening_cash < 0:
        raise HTTPException(status_code=400, detail="El monto inicial no puede ser negativo")

    session_obj = db.query(CashRegisterSessionDB).filter(CashRegisterSessionDB.session_date == target_date).first()
    if session_obj:
        if session_obj.status == "closed" and user.role != "admin":
            raise HTTPException(status_code=403, detail="Esta caja ya fue cerrada. Solo el administrador puede reabrirla.")
        session_obj.opening_cash = round(data.opening_cash, 2)
        session_obj.opened_by = user.full_name
        session_obj.opened_at = datetime.now()
        session_obj.status = "open"
        session_obj.notes = data.notes
    else:
        session_obj = CashRegisterSessionDB(
            session_date=target_date,
            opening_cash=round(data.opening_cash, 2),
            opened_by=user.full_name,
            opened_at=datetime.now(),
            status="open",
            notes=data.notes
        )
        db.add(session_obj)

    db.commit()
    return {"message": f"Caja iniciada con ${data.opening_cash:.2f}"}

@app.post("/api/cash-register/close")
def close_cash_register(data: CashCloseCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    target_date = data.session_date or datetime.now().strftime("%Y-%m-%d")
    session_obj = db.query(CashRegisterSessionDB).filter(CashRegisterSessionDB.session_date == target_date).first()
    if not session_obj:
        session_obj = CashRegisterSessionDB(
            session_date=target_date,
            opening_cash=0.0,
            opened_by=user.full_name,
            opened_at=datetime.now()
        )
        db.add(session_obj)

    metrics = calculate_day_cash_metrics(db, target_date)
    expected_cash = round(session_obj.opening_cash + metrics["cash_sales"] - metrics["expenses_total"], 2)
    counted_cash = round(data.counted_cash, 2)
    difference = round(counted_cash - expected_cash, 2)

    session_obj.expected_cash = expected_cash
    session_obj.counted_cash = counted_cash
    session_obj.difference = difference
    session_obj.total_cash_sales = metrics["cash_sales"]
    session_obj.total_transfer_sales = metrics["transfer_sales"]
    session_obj.total_credit_sales = metrics["credit_sales"]
    session_obj.total_expenses = metrics["expenses_total"]
    session_obj.status = "closed"
    session_obj.closed_by = user.full_name
    session_obj.closed_at = datetime.now()
    if data.notes:
        session_obj.notes = data.notes

    db.commit()
    return {
        "message": "Corte de caja registrado correctamente",
        "expected_cash": expected_cash,
        "counted_cash": counted_cash,
        "difference": difference
    }

@app.get("/api/summary")
def get_executive_summary(db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)):
    sales = db.query(SaleDB).all()
    expenses = db.query(ExpenseDB).all()
    mermas = db.query(MermaDB).all()
    clients = db.query(ClientDB).all()
    deliveries = db.query(DeliveryDB).all()

    total_sales = sum(s.total for s in sales)
    cash_sales = sum(s.total for s in sales if s.method == "efectivo")
    transfer_sales = sum(s.total for s in sales if s.method == "transferencia")
    credit_sales = sum(s.total for s in sales if s.method == "credito")
    total_expenses = sum(e.amount for e in expenses)
    total_mermas = sum(m.cost_impact for m in mermas)
    total_debt = sum(c.debt for c in clients)

    return {
        "total_sales": total_sales,
        "cash_sales": cash_sales,
        "transfer_sales": transfer_sales,
        "credit_sales": credit_sales,
        "total_expenses": total_expenses,
        "total_mermas": total_mermas,
        "total_debt": total_debt,
        "sales_count": len(sales),
        "active_deliveries": len([d for d in deliveries if d.status != "done"]),
        "recent_sales": [
            {
                "ticket_code": s.ticket_code,
                "total": s.total,
                "method": s.method,
                "client_name": s.client_name or "Mostrador / Público General",
                "cashier_username": s.cashier_username or "Caja 1",
                "items": s.items_summary,
                "created_at": s.created_at.isoformat() if s.created_at else None
            }
            for s in reversed(sales[-100:])
        ]
    }

@app.get("/api/reports/executive")
def get_executive_report(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    client_filter: Optional[str] = None,
    method_filter: Optional[str] = None,
    driver_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin)
):
    today_str = datetime.now().strftime("%Y-%m-%d")
    s_date = start_date or today_str
    e_date = end_date or s_date
    if e_date < s_date:
        s_date, e_date = e_date, s_date

    all_sales = db.query(SaleDB).order_by(SaleDB.id.desc()).all()
    all_deliveries = db.query(DeliveryDB).order_by(DeliveryDB.id.desc()).all()
    all_expenses = db.query(ExpenseDB).order_by(ExpenseDB.id.desc()).all()
    all_mermas = db.query(MermaDB).order_by(MermaDB.id.desc()).all()

    def in_range(dt_obj):
        if not dt_obj:
            return False
        d_str = dt_obj.strftime("%Y-%m-%d")
        return s_date <= d_str <= e_date

    # Filtrar ventas por rango de fechas, cliente y método
    filtered_sales = []
    for s in all_sales:
        if not in_range(s.created_at):
            continue
        c_name = (s.client_name or "Mostrador / Público General").strip()
        if client_filter and client_filter != "todos":
            if client_filter.lower() not in c_name.lower():
                continue
        if method_filter and method_filter != "todos":
            if s.method != method_filter:
                continue
        filtered_sales.append(s)

    # Filtrar envíos por rango de fechas y repartidor
    filtered_deliveries = []
    for d in all_deliveries:
        if not in_range(d.created_at):
            continue
        drv = (d.driver or "Sin Asignar").strip()
        if driver_filter and driver_filter != "todos":
            if driver_filter.lower() not in drv.lower():
                continue
        filtered_deliveries.append(d)

    filtered_expenses = [e for e in all_expenses if in_range(e.created_at)]
    filtered_mermas = [m for m in all_mermas if in_range(m.created_at)]

    # Totales financieros del periodo
    total_sales = round(sum(s.total for s in filtered_sales), 2)
    cash_sales = round(sum(s.total for s in filtered_sales if s.method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in filtered_sales if s.method == "transferencia"), 2)
    credit_sales = round(sum(s.total for s in filtered_sales if s.method == "credito"), 2)

    cash_count = len([s for s in filtered_sales if s.method == "efectivo"])
    transfer_count = len([s for s in filtered_sales if s.method == "transferencia"])
    credit_count = len([s for s in filtered_sales if s.method == "credito"])

    total_expenses = round(sum(e.amount for e in filtered_expenses), 2)
    total_mermas = round(sum(m.cost_impact for m in filtered_mermas), 2)

    # Agrupación por Cliente
    clients_map = {}
    for s in filtered_sales:
        cname = (s.client_name or "Mostrador / Público General").split("(")[0].strip() or "Mostrador / Público General"
        if cname not in clients_map:
            clients_map[cname] = {
                "client_name": cname,
                "tickets_count": 0,
                "cash_total": 0.0,
                "transfer_total": 0.0,
                "credit_total": 0.0,
                "total": 0.0
            }
        entry = clients_map[cname]
        entry["tickets_count"] += 1
        entry["total"] = round(entry["total"] + s.total, 2)
        if s.method == "efectivo":
            entry["cash_total"] = round(entry["cash_total"] + s.total, 2)
        elif s.method == "transferencia":
            entry["transfer_total"] = round(entry["transfer_total"] + s.total, 2)
        elif s.method == "credito":
            entry["credit_total"] = round(entry["credit_total"] + s.total, 2)

    by_client = sorted(clients_map.values(), key=lambda x: x["total"], reverse=True)

    # Agrupación por Repartidor
    drivers_map = {}
    for d in filtered_deliveries:
        drv = (d.driver or "Por Asignar").strip()
        if drv not in drivers_map:
            drivers_map[drv] = {
                "driver": drv,
                "total_orders": 0,
                "delivered_orders": 0,
                "pending_orders": 0,
                "total_amount": 0.0
            }
        d_entry = drivers_map[drv]
        d_entry["total_orders"] += 1
        d_entry["total_amount"] = round(d_entry["total_amount"] + d.amount, 2)
        if d.status == "done":
            d_entry["delivered_orders"] += 1
        else:
            d_entry["pending_orders"] += 1

    by_driver = sorted(drivers_map.values(), key=lambda x: x["total_orders"], reverse=True)

    return {
        "start_date": s_date,
        "end_date": e_date,
        "totals": {
            "total_sales": total_sales,
            "tickets_count": len(filtered_sales),
            "cash_sales": cash_sales,
            "cash_count": cash_count,
            "transfer_sales": transfer_sales,
            "transfer_count": transfer_count,
            "credit_sales": credit_sales,
            "credit_count": credit_count,
            "total_expenses": total_expenses,
            "total_mermas": total_mermas,
            "deliveries_count": len(filtered_deliveries),
            "deliveries_done": len([d for d in filtered_deliveries if d.status == "done"]),
            "deliveries_amount": round(sum(d.amount for d in filtered_deliveries), 2)
        },
        "by_client": by_client,
        "by_driver": by_driver,
        "sales": [
            {
                "ticket_code": s.ticket_code,
                "total": s.total,
                "method": s.method,
                "client_name": s.client_name or "Mostrador / Público General",
                "cashier_username": s.cashier_username or "Caja 1",
                "items": s.items_summary,
                "created_at": s.created_at.isoformat() if s.created_at else None
            }
            for s in filtered_sales
        ],
        "deliveries": [
            {
                "order_code": d.order_code or f"D-{d.id}",
                "client_name": d.client_name,
                "address": d.address,
                "items": d.items,
                "amount": d.amount,
                "status": d.status,
                "driver": d.driver,
                "created_at": d.created_at.isoformat() if d.created_at else None
            }
            for d in filtered_deliveries
        ]
    }
@app.get("/api/deliveries")
def get_deliveries(db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    return db.query(DeliveryDB).order_by(DeliveryDB.id.desc()).all()

@app.post("/api/deliveries")
def create_delivery(deliv: DeliveryCreate, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    count = db.query(DeliveryDB).count()
    new_d = DeliveryDB(order_code=f"D-{101 + count}", **deliv.model_dump())
    db.add(new_d)
    db.commit()
    db.refresh(new_d)
    return new_d

@app.patch("/api/deliveries/{delivery_id}/status")
def update_delivery_status(delivery_id: int, status_value: str, db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)):
    deliv = db.query(DeliveryDB).filter(DeliveryDB.id == delivery_id).first()
    if not deliv:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    deliv.status = status_value
    if status_value == "transit":
        deliv.transit_at = datetime.now()
    elif status_value == "done":
        deliv.delivered_at = datetime.now()
    db.commit()
    return deliv

# ------------------------------------------------------------------
# 8. SERVIR INTERFAZ WEB (ARCHIVOS HTML EN CARPETA /static)
# ------------------------------------------------------------------
os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def serve_frontend():
    if os.path.exists("static/index.html"):
        return FileResponse("static/index.html")
    return {"mensaje": "Servidor Carnicería Yayis en línea. Coloca tu index.html en la carpeta static/"}

# Para ejecutar directamente: python main.py
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)