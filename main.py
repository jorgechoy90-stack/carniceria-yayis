import os
import base64
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, ForeignKey, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt

# ==============================================================================
# 1. CONFIGURACIÓN DE BASE DE DATOS Y SEGURIDAD
# ==============================================================================
SECRET_KEY = os.environ.get("SECRET_KEY", "carniceria_yayis_super_secret_key_2026")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 14

DATABASE_URL = os.environ.get("DATABASE_URL", "")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

if DATABASE_URL:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    engine = create_engine("sqlite:///./yayis.db", connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")

# ==============================================================================
# 2. MODELOS DE BASE DE DATOS (TABLAS)
# ==============================================================================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="cajero")

class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    unit = Column(String, default="kg")
    price = Column(Float, nullable=False)
    cost = Column(Float, nullable=False)
    stock = Column(Float, default=0.0)
    min_stock = Column(Float, default=5.0)
    emoji = Column(String, default="🥩")
    image_url = Column(Text, default="")

class Client(Base):
    __tablename__ = "clients"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    alias = Column(String, default="")
    phone = Column(String, nullable=False)
    address = Column(String, default="")
    birthday = Column(String, default="")
    debt = Column(Float, default=0.0)

class Sale(Base):
    __tablename__ = "sales"
    id = Column(Integer, primary_key=True, index=True)
    ticket_code = Column(String, unique=True, index=True)
    created_at = Column(DateTime, default=datetime.now)
    total = Column(Float, nullable=False)
    method = Column(String, nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=True)
    client_name = Column(String, default="Mostrador")
    cashier_name = Column(String, default="Caja 1")
    items_summary = Column(Text, default="")

class Delivery(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    order_code = Column(String, unique=True, index=True)
    client_name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, nullable=False)
    items = Column(Text, nullable=False)
    amount = Column(Float, nullable=False)
    pay_with = Column(Float, default=0.0)
    status = Column(String, default="prep")
    driver = Column(String, default="Carlos (Moto 1)")
    created_at = Column(DateTime, default=datetime.now)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)

class Merma(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.now)
    product_name = Column(String, nullable=False)
    qty_text = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    cost_impact = Column(Float, nullable=False)
    notes = Column(String, default="")

class Expense(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    created_at = Column(DateTime, default=datetime.now)
    concept = Column(String, nullable=False)
    category = Column(String, default="Insumos")
    amount = Column(Float, nullable=False)
    person = Column(String, default="Caja 1")

class RecurringBill(Base):
    __tablename__ = "recurring_bills"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    service_num = Column(String, default="")
    amount = Column(Float, nullable=False)
    due_date = Column(String, default="")
    status = Column(String, default="green")

class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    product = Column(String, nullable=False)
    phone = Column(String, default="")
    debt = Column(Float, default=0.0)
    due_date = Column(String, default="")

class CashRegisterSession(Base):
    __tablename__ = "cash_sessions"
    id = Column(Integer, primary_key=True, index=True)
    date_str = Column(String, unique=True, index=True, nullable=False)
    opened_at = Column(DateTime, default=datetime.now)
    opened_by = Column(String, default="Caja 1")
    opening_cash = Column(Float, default=0.0)
    status = Column(String, default="open")
    closed_at = Column(DateTime, nullable=True)
    closed_by = Column(String, default="")
    expected_cash = Column(Float, default=0.0)
    counted_cash = Column(Float, default=0.0)
    difference = Column(Float, default=0.0)
    notes = Column(String, default="")

Base.metadata.create_all(bind=engine)

# Asegurar que image_url y alias existan en PostgreSQL y SQLite
with engine.begin() as conn:
    if DATABASE_URL:
        try:
            conn.execute(text("ALTER TABLE products ALTER COLUMN image_url TYPE TEXT"))
        except Exception:
            pass
        try:
            conn.execute(text("ALTER TABLE clients ADD COLUMN alias VARCHAR DEFAULT ''"))
        except Exception:
            pass
    else:
        for alter_sql in [
            "ALTER TABLE products ADD COLUMN image_url TEXT DEFAULT ''",
            "ALTER TABLE deliveries ADD COLUMN pay_with FLOAT DEFAULT 0.0",
            "ALTER TABLE deliveries ADD COLUMN transit_at DATETIME",
            "ALTER TABLE deliveries ADD COLUMN delivered_at DATETIME",
            "ALTER TABLE suppliers ADD COLUMN phone VARCHAR DEFAULT ''",
            "ALTER TABLE clients ADD COLUMN alias VARCHAR DEFAULT ''",
        ]:
            try:
                conn.execute(text(alter_sql))
            except Exception:
                pass

# ==============================================================================
# 3. ESQUEMAS DE VALIDACIÓN (PYDANTIC)
# ==============================================================================
class UserCreate(BaseModel):
    username: str
    full_name: str
    password: str
    role: Optional[str] = "cajero"

class UserPasswordUpdate(BaseModel):
    new_password: str

class UserUpdate(BaseModel):
    username: Optional[str] = None
    full_name: str
    role: str
    new_password: Optional[str] = ""

class ProductCreate(BaseModel):
    name: str
    category: str
    unit: str
    price: float
    cost: float
    stock: float
    min_stock: Optional[float] = 5.0
    emoji: Optional[str] = "🥩"
    image_url: Optional[str] = ""

class ClientCreate(BaseModel):
    name: str
    alias: Optional[str] = ""
    phone: str
    address: Optional[str] = ""
    birthday: Optional[str] = ""
    debt: Optional[float] = None

class SaleItemSchema(BaseModel):
    id: int
    name: str
    unit: str
    price: float
    quantity: float

class SaleCreate(BaseModel):
    total: float
    method: str
    client_id: Optional[int] = None
    client_name: Optional[str] = "Mostrador"
    items: List[SaleItemSchema]

class DeliveryCreate(BaseModel):
    client_name: str
    phone: str
    address: str
    items: str
    amount: float
    pay_with: Optional[float] = 0.0
    driver: Optional[str] = "Carlos (Moto 1)"

class MermaCreate(BaseModel):
    product_id: int
    quantity: float
    reason: str
    notes: Optional[str] = ""

class ExpenseCreate(BaseModel):
    concept: str
    category: Optional[str] = "Operación"
    amount: float
    person: Optional[str] = "Caja 1"

class BillCreate(BaseModel):
    name: str
    service_num: Optional[str] = ""
    amount: float
    due_date: Optional[str] = ""
    status: Optional[str] = "green"

class SupplierCreate(BaseModel):
    name: str
    product: str
    phone: Optional[str] = ""
    debt: Optional[float] = 0.0
    due_date: Optional[str] = ""

class CashOpenCreate(BaseModel):
    date_str: str
    opening_cash: float

class CashCloseCreate(BaseModel):
    date_str: str
    counted_cash: float
    notes: Optional[str] = ""

# ==============================================================================
# 4. SEGURIDAD, CONTRASEÑAS Y TOKENS JWT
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

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sesión expirada o no autorizada",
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
    if user is None:
        raise credentials_exception
    return user

def require_admin(current_user: User = Depends(get_current_user)):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: Solo el Administrador/Dueño puede realizar esta acción."
        )
    return current_user

# ==============================================================================
# 5. DATOS INICIALES AUTOMÁTICOS
# ==============================================================================
def seed_initial_data():
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            users = [
                User(username="admin", full_name="Administrador / Dueño", hashed_password=get_password_hash("yayis2026"), role="admin"),
                User(username="caja1", full_name="Cajero Mostrador 1", hashed_password=get_password_hash("caja123"), role="cajero"),
                User(username="reparto1", full_name="Carlos (Moto Reparto)", hashed_password=get_password_hash("moto123"), role="reparto"),
            ]
            db.add_all(users)

        if db.query(Product).count() == 0:
            products = [
                Product(name="Bistec de Res Selecto", category="res_puerco", unit="kg", price=198.0, cost=145.0, stock=34.5, emoji="🥩"),
                Product(name="Costilla de Res para Caldo", category="res_puerco", unit="kg", price=135.0, cost=95.0, stock=22.1, emoji="🍖"),
                Product(name="Molida Especial de Res", category="res_puerco", unit="kg", price=175.0, cost=125.0, stock=18.4, emoji="🥩"),
                Product(name="Chuleta Ahumada de Puerco", category="res_puerco", unit="kg", price=128.0, cost=89.0, stock=26.8, emoji="🥓"),
                Product(name="Costilla de Puerco Fresca", category="res_puerco", unit="kg", price=138.0, cost=98.0, stock=19.3, emoji="🍖"),
                Product(name="Pollo Asado Yayis (Entero)", category="pollo", unit="pza", price=175.0, cost=105.0, stock=18.0, emoji="🍗"),
                Product(name="Medio Pollo Asado", category="pollo", unit="pza", price=95.0, cost=55.0, stock=12.0, emoji="🍗"),
                Product(name="Pechuga de Pollo Fresca", category="pollo", unit="kg", price=115.0, cost=82.0, stock=28.5, emoji="🍗"),
                Product(name="Aguacate Hass", category="verduras", unit="kg", price=78.0, cost=52.0, stock=14.2, emoji="🥑"),
                Product(name="Jitomate Saladet", category="verduras", unit="kg", price=26.0, cost=16.0, stock=32.5, emoji="🍅"),
                Product(name="Cebolla Blanca", category="verduras", unit="kg", price=24.0, cost=14.0, stock=28.0, emoji="🧅"),
                Product(name="Manteca de Cerdo Pura (1L)", category="abarrotes", unit="kg", price=55.0, cost=36.0, stock=16.0, emoji="🥣"),
                Product(name="Tortilla Calientita (1 Kg)", category="abarrotes", unit="kg", price=24.0, cost=19.0, stock=40.0, emoji="🫓"),
                Product(name="Coca Cola 2.5 Litros", category="abarrotes", unit="pza", price=44.0, cost=36.0, stock=24.0, emoji="🥤"),
            ]
            db.add_all(products)

        if db.query(RecurringBill).count() == 0:
            bills = [
                RecurringBill(name="Luz CFE (Enfriadores)", service_num="RPU-449081290", amount=4850.0, due_date="2026-12-05", status="yellow"),
                RecurringBill(name="Renta del Local", service_num="Arrendador: Don Javier", amount=6500.0, due_date="2026-12-28", status="green"),
                RecurringBill(name="Agua Potable SMAPA", service_num="Contrato 8921-A", amount=480.0, due_date="2026-12-20", status="green"),
                RecurringBill(name="Internet Telmex Caja", service_num="961-614-2200", amount=499.0, due_date="2026-11-30", status="red"),
            ]
            db.add_all(bills)

        if db.query(Supplier).count() == 0:
            suppliers = [
                Supplier(name="Rastro Frigorífico Los Altos", product="Canales de Res y Cerdo", phone="9611112233", debt=12400.0, due_date="Viernes"),
                Supplier(name="Granjas Avícolas del Sur", product="Pollo Fresco", phone="9614445566", debt=3200.0, due_date="Miércoles"),
            ]
            db.add_all(suppliers)

        if db.query(Client).count() == 0:
            clients = [
                Client(name="Doña Carmen Rojas", alias="La Sra. de la tienda azul", phone="9611234567", address="Col. San José, Calle Central #452", birthday="1985-12-05", debt=340.0),
                Client(name="Don Roberto Méndez", alias="Don Beto taller", phone="9619876543", address="Fracc. Las Palmas, Manzana 4 Lote 12", birthday="1979-12-10", debt=950.0),
                Client(name="Lic. Fernanda Solís", alias="", phone="9615551234", address="Av. 5 de Mayo #128, Centro", birthday="1992-06-24", debt=0.0),
            ]
            db.add_all(clients)

        db.commit()
    finally:
        db.close()

seed_initial_data()

# ==============================================================================
# 6. INICIALIZACIÓN DE FASTAPI Y ARCHIVOS ESTÁTICOS
# ==============================================================================
app = FastAPI(title="Carnicería Yayis API & POS")

os.makedirs("static", exist_ok=True)
os.makedirs("static/uploads", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
def serve_frontend():
    return FileResponse("static/index.html")

# ==============================================================================
# 7. ENDPOINTS DE AUTENTICACIÓN Y GESTIÓN DE USUARIOS
# ==============================================================================
@app.post("/api/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos"
        )
    access_token = create_access_token(data={"sub": user.username, "role": user.role})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "role": user.role
        }
    }

@app.get("/api/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role
    }

@app.get("/api/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).all()
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role} for u in users]

@app.post("/api/users")
def create_user(payload: UserCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    clean_username = payload.username.strip().lower()
    if db.query(User).filter(User.username == clean_username).first():
        raise HTTPException(status_code=400, detail="Ese nombre de usuario ya existe.")
    new_user = User(
        username=clean_username,
        full_name=payload.full_name.strip(),
        hashed_password=get_password_hash(payload.password),
        role=payload.role or "cajero"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"message": "Usuario creado exitosamente", "id": new_user.id}

@app.patch("/api/users/{user_id}/password")
def update_user_password(user_id: int, payload: UserPasswordUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    user.hashed_password = get_password_hash(payload.new_password)
    db.commit()
    return {"message": f"Contraseña actualizada para {user.username}"}

@app.put("/api/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if payload.username and user.username != "admin":
        clean_username = payload.username.strip().lower()
        existing = db.query(User).filter(User.username == clean_username, User.id != user_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Ese nombre de usuario ya está en uso.")
        user.username = clean_username
    user.full_name = payload.full_name.strip()
    if user.username != "admin":
        user.role = payload.role
    if payload.new_password and payload.new_password.strip():
        user.hashed_password = get_password_hash(payload.new_password.strip())
    db.commit()
    db.refresh(user)
    return {"message": "Usuario actualizado correctamente", "id": user.id}

@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if user.username == "admin":
        raise HTTPException(status_code=400, detail="No se puede eliminar al administrador principal.")
    db.delete(user)
    db.commit()
    return {"message": "Usuario eliminado"}

# ==============================================================================
# 8. ENDPOINTS DE INVENTARIO Y PRODUCTOS (FOTOS PERMANENTES EN BASE DE DATOS)
# ==============================================================================
@app.get("/api/products")
def get_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Product).order_by(Product.id.desc()).all()

@app.post("/api/products/upload-image")
async def upload_product_image(file: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    ext = os.path.splitext(file.filename or "")[1].lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif"
    }
    if ext not in mime_map:
        raise HTTPException(status_code=400, detail="Formato de imagen no válido. Usa JPG, PNG o WEBP.")
    content = await file.read()
    if len(content) > 2_500_000:
        raise HTTPException(status_code=400, detail="La imagen es muy pesada (máximo 2.5 MB).")
    b64 = base64.b64encode(content).decode("utf-8")
    data_url = f"data:{mime_map[ext]};base64,{b64}"
    return {"image_url": data_url}

@app.post("/api/products")
def create_product(payload: ProductCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = payload.dict()
    data["min_stock"] = data.get("min_stock") if data.get("min_stock") is not None else 5.0
    data["emoji"] = data.get("emoji") or "🥩"
    data["image_url"] = data.get("image_url") or ""
    prod = Product(**data)
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod

@app.put("/api/products/{prod_id}")
def update_product(prod_id: int, payload: ProductCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    data = payload.dict()
    data["min_stock"] = data.get("min_stock") if data.get("min_stock") is not None else 5.0
    data["emoji"] = data.get("emoji") or "🥩"
    data["image_url"] = data.get("image_url") or ""
    for key, val in data.items():
        setattr(prod, key, val)
    db.commit()
    db.refresh(prod)
    return prod

@app.delete("/api/products/{prod_id}")
def delete_product(prod_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    db.delete(prod)
    db.commit()
    return {"message": "Producto eliminado"}

@app.post("/api/mermas")
def create_merma(payload: MermaCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = max(0.0, prod.stock - payload.quantity)
    impact = payload.quantity * prod.cost
    merma = Merma(
        product_name=prod.name,
        qty_text=f"{payload.quantity:.3f} {prod.unit}",
        reason=payload.reason,
        cost_impact=impact,
        notes=payload.notes or ""
    )
    db.add(merma)
    db.commit()
    return {"message": "Merma registrada y descontada de inventario"}

@app.get("/api/mermas")
def get_mermas(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Merma).order_by(Merma.id.desc()).limit(30).all()

# ==============================================================================
# 9. ENDPOINTS DE VENTAS (POS) Y CLIENTES
# ==============================================================================
@app.post("/api/sales")
def create_sale(payload: SaleCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items_desc = []
    for item in payload.items:
        prod = db.query(Product).filter(Product.id == item.id).first()
        if prod:
            prod.stock = max(0.0, prod.stock - item.quantity)
        items_desc.append(f"{item.quantity}{item.unit} {item.name}")

    new_client_debt = None
    if payload.method == "credito" and payload.client_id:
        client = db.query(Client).filter(Client.id == payload.client_id).first()
        if client:
            client.debt += payload.total
            new_client_debt = client.debt

    last_sale = db.query(Sale).order_by(Sale.id.desc()).first()
    next_num = 1001 + (last_sale.id if last_sale else 0)
    ticket_code = f"TK-{next_num}"

    sale = Sale(
        ticket_code=ticket_code,
        total=payload.total,
        method=payload.method,
        client_id=payload.client_id,
        client_name=payload.client_name or "Mostrador",
        cashier_name=current_user.full_name,
        items_summary=", ".join(items_desc)
    )
    db.add(sale)
    db.commit()
    db.refresh(sale)
    return {
        "ticket_code": ticket_code,
        "id": sale.id,
        "created_at": sale.created_at.isoformat(),
        "new_debt": new_client_debt
    }

@app.get("/api/clients")
def get_clients(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Client).order_by(Client.name.asc()).all()

@app.post("/api/clients")
def create_client(payload: ClientCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = Client(
        name=payload.name.strip(),
        alias=(payload.alias or "").strip(),
        phone=payload.phone.strip(),
        address=(payload.address or "").strip(),
        birthday=payload.birthday or "",
        debt=payload.debt if payload.debt is not None else 0.0
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client

@app.put("/api/clients/{client_id}")
def update_client(client_id: int, payload: ClientCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    client.name = payload.name.strip()
    client.alias = (payload.alias or "").strip()
    client.phone = payload.phone.strip()
    client.address = (payload.address or "").strip()
    client.birthday = payload.birthday or ""
    if payload.debt is not None:
        client.debt = max(0.0, payload.debt)
    db.commit()
    db.refresh(client)
    return client

@app.delete("/api/clients/{client_id}")
def delete_client(client_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    db.delete(client)
    db.commit()
    return {"message": "Cliente eliminado"}

@app.post("/api/clients/{client_id}/pay")
def pay_client_debt(client_id: int, amount: float, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    client.debt = max(0.0, client.debt - amount)
    db.commit()
    return {"message": "Abono registrado", "new_debt": client.debt}

# ==============================================================================
# 10. ENDPOINTS DE ENVÍOS A DOMICILIO
# ==============================================================================
@app.get("/api/deliveries")
def get_deliveries(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Delivery).order_by(Delivery.id.desc()).limit(100).all()

@app.post("/api/deliveries")
def create_delivery(payload: DeliveryCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role == "reparto":
        raise HTTPException(status_code=403, detail="El rol de Repartidor es solo de lectura y no puede crear envíos.")
    last_deliv = db.query(Delivery).order_by(Delivery.id.desc()).first()
    next_num = 101 + (last_deliv.id if last_deliv else 0)
    pay_val = payload.pay_with if (payload.pay_with and payload.pay_with > 0) else payload.amount

    deliv = Delivery(
        order_code=f"ENV-{next_num}",
        client_name=payload.client_name.strip(),
        phone=payload.phone.strip(),
        address=payload.address.strip(),
        items=payload.items.strip(),
        amount=float(payload.amount),
        pay_with=float(pay_val),
        driver=(payload.driver or "Carlos (Moto 1)").strip(),
        status="prep"
    )
    db.add(deliv)
    db.commit()
    db.refresh(deliv)
    return deliv

@app.patch("/api/deliveries/{deliv_id}/status")
def update_delivery_status(deliv_id: int, status_value: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role == "reparto":
        raise HTTPException(status_code=403, detail="Solo Administrador o Cajero puede despachar o marcar como entregado.")
    deliv = db.query(Delivery).filter(Delivery.id == deliv_id).first()
    if not deliv:
        raise HTTPException(status_code=404, detail="Envío no encontrado")
    deliv.status = status_value
    now = datetime.now()
    if status_value == "transit":
        deliv.transit_at = now
    elif status_value == "done":
        if not deliv.transit_at:
            deliv.transit_at = now
        deliv.delivered_at = now
    db.commit()
    return {"message": "Estatus actualizado"}

# ==============================================================================
# 11. PROVEEDORES, GASTOS, SERVICIOS FIJOS, CORTE DE CAJA Y REPORTE EJECUTIVO
# ==============================================================================
@app.get("/api/bills")
def get_bills(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(RecurringBill).all()

@app.post("/api/bills")
def create_bill(payload: BillCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    bill = RecurringBill(**payload.dict())
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return bill

@app.put("/api/bills/{bill_id}")
def update_bill(bill_id: int, payload: BillCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    bill = db.query(RecurringBill).filter(RecurringBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    for key, val in payload.dict().items():
        setattr(bill, key, val)
    db.commit()
    db.refresh(bill)
    return bill

@app.delete("/api/bills/{bill_id}")
def delete_bill(bill_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    bill = db.query(RecurringBill).filter(RecurringBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    db.delete(bill)
    db.commit()
    return {"message": "Servicio eliminado"}

@app.post("/api/bills/{bill_id}/pay")
def pay_bill(bill_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(RecurringBill).filter(RecurringBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    exp = Expense(concept=f"Pago Servicio: {bill.name}", category="Servicios Fijos", amount=bill.amount, person=current_user.full_name)
    db.add(exp)
    bill.status = "green"
    if len(bill.due_date) == 10 and "-" in bill.due_date:
        try:
            dt = datetime.strptime(bill.due_date, "%Y-%m-%d")
            next_month = dt.month + 1 if dt.month < 12 else 1
            next_year = dt.year if dt.month < 12 else dt.year + 1
            day = min(dt.day, 28)
            bill.due_date = f"{next_year:04d}-{next_month:02d}-{day:02d}"
        except Exception:
            bill.due_date = "Al corriente (Siguiente mes)"
    else:
        bill.due_date = "Al corriente (Siguiente mes)"
    db.commit()
    return {"message": "Servicio pagado y registrado en gastos"}

@app.get("/api/expenses")
def get_expenses(date_str: Optional[str] = None, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Expense)
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d")
            start_dt = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
            end_dt = start_dt + timedelta(days=1)
            query = query.filter(Expense.created_at >= start_dt, Expense.created_at < end_dt)
        except ValueError:
            pass
    return query.order_by(Expense.id.desc()).limit(100).all()

@app.post("/api/expenses")
def create_expense(payload: ExpenseCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exp = Expense(**payload.dict())
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return exp

@app.get("/api/suppliers")
def get_suppliers(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Supplier).all()

@app.post("/api/suppliers")
def create_supplier(payload: SupplierCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = Supplier(**payload.dict())
    db.add(sup)
    db.commit()
    db.refresh(sup)
    return sup

@app.put("/api/suppliers/{sup_id}")
def update_supplier(sup_id: int, payload: SupplierCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == sup_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    for key, val in payload.dict().items():
        setattr(sup, key, val)
    db.commit()
    db.refresh(sup)
    return sup

@app.delete("/api/suppliers/{sup_id}")
def delete_supplier(sup_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == sup_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    db.delete(sup)
    db.commit()
    return {"message": "Proveedor eliminado"}

@app.post("/api/suppliers/{sup_id}/pay")
def pay_supplier(sup_id: int, amount: float, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == sup_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    sup.debt = max(0.0, sup.debt - amount)
    if sup.debt == 0:
        sup.due_date = "Al corriente"
    exp = Expense(concept=f"Abono Proveedor: {sup.name}", category="Proveedores", amount=amount, person=current_user.full_name)
    db.add(exp)
    db.commit()
    return {"message": "Pago a proveedor registrado"}

@app.post("/api/suppliers/{sup_id}/charge")
def add_supplier_debt(sup_id: int, amount: float, due_date: Optional[str] = None, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == sup_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    if amount <= 0:
        raise HTTPException(status_code=400, detail="El monto debe ser mayor a cero")
    sup.debt += amount
    if due_date and due_date.strip():
        sup.due_date = due_date.strip()
    db.commit()
    db.refresh(sup)
    return {"message": f"Se sumaron ${amount:.2f} a la deuda de {sup.name}", "new_debt": sup.debt}

# ==============================================================================
# 11B. INICIO Y CORTE DE CAJA DIARIO Y POR RANGO DE FECHAS
# ==============================================================================
def _compute_day_cash_metrics(target_date_str: str, db: Session, end_date_str: Optional[str] = None):
    try:
        dt_start = datetime.strptime(target_date_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        dt_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        target_date_str = dt_start.strftime("%Y-%m-%d")

    e_str = end_date_str or target_date_str
    try:
        dt_end_base = datetime.strptime(e_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        dt_end_base = dt_start
        e_str = target_date_str

    if dt_end_base < dt_start:
        dt_end_base = dt_start
        e_str = target_date_str

    start_dt = dt_start
    end_dt = dt_end_base + timedelta(days=1)
    is_range = (e_str != target_date_str)

    day_sales = db.query(Sale).filter(Sale.created_at >= start_dt, Sale.created_at < end_dt).all()
    day_expenses = db.query(Expense).filter(Expense.created_at >= start_dt, Expense.created_at < end_dt).all()

    cash_sales = sum(s.total for s in day_sales if s.method == "efectivo")
    transfer_sales = sum(s.total for s in day_sales if s.method == "transferencia")
    credit_sales = sum(s.total for s in day_sales if s.method == "credito")
    total_sales = sum(s.total for s in day_sales)
    total_expenses = sum(e.amount for e in day_expenses)

    if is_range:
        sessions = db.query(CashRegisterSession).filter(
            CashRegisterSession.date_str >= target_date_str,
            CashRegisterSession.date_str <= e_str
        ).all()
        opening_cash = sum(s.opening_cash for s in sessions)
        session_payload = None
    else:
        session = db.query(CashRegisterSession).filter(CashRegisterSession.date_str == target_date_str).first()
        opening_cash = session.opening_cash if session else 0.0
        session_payload = {
            "id": session.id,
            "date_str": session.date_str,
            "opened_at": session.opened_at.isoformat() if session.opened_at else None,
            "opened_by": session.opened_by,
            "opening_cash": session.opening_cash,
            "status": session.status,
            "closed_at": session.closed_at.isoformat() if session.closed_at else None,
            "closed_by": session.closed_by,
            "expected_cash": session.expected_cash if session.status == "closed" else (opening_cash + cash_sales - total_expenses),
            "counted_cash": session.counted_cash,
            "difference": session.difference,
            "notes": session.notes
        } if session else None

    expected_cash = opening_cash + cash_sales - total_expenses

    return {
        "date_str": target_date_str,
        "end_date_str": e_str,
        "is_range": is_range,
        "session": session_payload,
        "opening_cash": opening_cash,
        "cash_sales": cash_sales,
        "transfer_sales": transfer_sales,
        "credit_sales": credit_sales,
        "total_sales": total_sales,
        "sales_count": len(day_sales),
        "total_expenses": total_expenses,
        "expenses_count": len(day_expenses),
        "expected_cash": expected_cash
    }

@app.get("/api/cash-register")
def get_cash_register(
    date_str: Optional[str] = None,
    end_date_str: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    target = date_str or datetime.now().strftime("%Y-%m-%d")
    return _compute_day_cash_metrics(target, db, end_date_str)

@app.post("/api/cash-register/open")
def open_cash_register(payload: CashOpenCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    session = db.query(CashRegisterSession).filter(CashRegisterSession.date_str == payload.date_str).first()
    if session:
        session.opening_cash = max(0.0, payload.opening_cash)
        session.opened_by = current_user.full_name
        if session.status == "closed":
            session.status = "open"
            session.closed_at = None
            session.closed_by = ""
    else:
        session = CashRegisterSession(
            date_str=payload.date_str,
            opened_at=datetime.now(),
            opened_by=current_user.full_name,
            opening_cash=max(0.0, payload.opening_cash),
            status="open"
        )
        db.add(session)
    db.commit()
    return _compute_day_cash_metrics(payload.date_str, db)

@app.post("/api/cash-register/close")
def close_cash_register(payload: CashCloseCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    metrics = _compute_day_cash_metrics(payload.date_str, db)
    expected = metrics["expected_cash"]
    counted = max(0.0, payload.counted_cash)
    diff = counted - expected

    session = db.query(CashRegisterSession).filter(CashRegisterSession.date_str == payload.date_str).first()
    if not session:
        session = CashRegisterSession(
            date_str=payload.date_str,
            opened_at=datetime.now(),
            opened_by=current_user.full_name,
            opening_cash=0.0
        )
        db.add(session)

    session.status = "closed"
    session.closed_at = datetime.now()
    session.closed_by = current_user.full_name
    session.expected_cash = expected
    session.counted_cash = counted
    session.difference = diff
    session.notes = (payload.notes or "").strip()
    db.commit()
    return _compute_day_cash_metrics(payload.date_str, db)

@app.get("/api/summary")
def get_dashboard_summary(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sales = db.query(Sale).all()
    clients = db.query(Client).all()
    expenses = db.query(Expense).all()
    mermas = db.query(Merma).all()
    deliveries = db.query(Delivery).all()

    total_sales = sum(s.total for s in sales)
    cash_sales = sum(s.total for s in sales if s.method == "efectivo")
    transfer_sales = sum(s.total for s in sales if s.method == "transferencia")
    credit_sales = sum(s.total for s in sales if s.method == "credito")
    total_debt = sum(c.debt for c in clients)
    total_expenses = sum(e.amount for e in expenses)
    total_mermas = sum(m.cost_impact for m in mermas)

    return {
        "total_sales": total_sales,
        "cash_sales": cash_sales,
        "transfer_sales": transfer_sales,
        "credit_sales": credit_sales,
        "total_debt": total_debt,
        "total_expenses": total_expenses,
        "total_mermas": total_mermas,
        "deliveries_count": len(deliveries),
        "recent_sales": [
            {
                "id": s.id,
                "ticket_code": s.ticket_code,
                "client_name": s.client_name,
                "cashier_name": s.cashier_name,
                "total": s.total,
                "method": s.method,
                "items": s.items_summary,
                "created_at": s.created_at.isoformat() if s.created_at else None
            } for s in reversed(sales[-100:])
        ]
    }

@app.get("/api/reports")
def get_executive_reports(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    today_str = datetime.now().strftime("%Y-%m-%d")
    s_str = start_date or today_str
    e_str = end_date or s_str

    try:
        dt_start = datetime.strptime(s_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        dt_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        s_str = dt_start.strftime("%Y-%m-%d")

    try:
        dt_end_base = datetime.strptime(e_str, "%Y-%m-%d").replace(hour=0, minute=0, second=0, microsecond=0)
    except ValueError:
        dt_end_base = dt_start
        e_str = s_str

    if dt_end_base < dt_start:
        dt_end_base = dt_start
        e_str = s_str

    dt_end = dt_end_base + timedelta(days=1)

    sales = db.query(Sale).filter(Sale.created_at >= dt_start, Sale.created_at < dt_end).order_by(Sale.created_at.desc()).all()
    deliveries = db.query(Delivery).filter(Delivery.created_at >= dt_start, Delivery.created_at < dt_end).order_by(Delivery.created_at.desc()).all()
    expenses = db.query(Expense).filter(Expense.created_at >= dt_start, Expense.created_at < dt_end).order_by(Expense.created_at.desc()).all()
    mermas = db.query(Merma).filter(Merma.created_at >= dt_start, Merma.created_at < dt_end).order_by(Merma.created_at.desc()).all()

    return {
        "start_date": s_str,
        "end_date": e_str,
        "sales": [
            {
                "id": s.id,
                "ticket_code": s.ticket_code,
                "created_at": s.created_at.isoformat() if s.created_at else None,
                "total": s.total,
                "method": s.method,
                "client_id": s.client_id,
                "client_name": s.client_name,
                "cashier_name": s.cashier_name,
                "items": s.items_summary
            } for s in sales
        ],
        "deliveries": [
            {
                "id": d.id,
                "order_code": d.order_code,
                "client_name": d.client_name,
                "phone": d.phone,
                "address": d.address,
                "items": d.items,
                "amount": d.amount,
                "status": d.status,
                "driver": d.driver,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None
            } for d in deliveries
        ],
        "expenses": [
            {
                "id": e.id,
                "created_at": e.created_at.isoformat() if e.created_at else None,
                "concept": e.concept,
                "category": e.category,
                "amount": e.amount,
                "person": e.person
            } for e in expenses
        ],
        "mermas": [
            {
                "id": m.id,
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "product_name": m.product_name,
                "qty_text": m.qty_text,
                "reason": m.reason,
                "cost_impact": m.cost_impact
            } for m in mermas
        ]
    }

# ==============================================================================
# 12. ARRANQUE DEL SERVIDOR LOCAL
# ==============================================================================
if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    print("\n========================================================")
    print(f" SERVIDOR DE CARNICERÍA YAYIS ENCENDIDO EN PUERTO {port} ")
    print("========================================================\n")
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
