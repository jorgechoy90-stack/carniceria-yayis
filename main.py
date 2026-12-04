import os
import json
import uuid
import shutil
import base64
from datetime import datetime, date, timedelta
from typing import List, Optional

from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, Text, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt

# =====================================================================
# 1. CONFIGURACIÓN DE BASE DE DATOS (NUBE POSTGRESQL O LOCAL SQLITE)
# =====================================================================
os.makedirs("static/uploads", exist_ok=True)

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if DATABASE_URL:
    if DATABASE_URL.startswith("postgres://"):
        DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
    elif DATABASE_URL.startswith("postgresql://") and "+psycopg" not in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
else:
    DATABASE_URL_LOCAL = "sqlite:///./yayis.db"
    engine = create_engine(DATABASE_URL_LOCAL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

SECRET_KEY = os.environ.get("SECRET_KEY", "carniceria_yayis_super_secreto_2026_mx")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 14

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


# =====================================================================
# 2. MODELOS DE BASE DE DATOS (TABLAS)
# =====================================================================
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, default="cajero")  # admin | cajero | reparto
    hashed_password = Column(String, nullable=False)
    active = Column(Boolean, default=True)


class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=False)
    unit = Column(String, default="kg")
    price = Column(Float, nullable=False)
    stock = Column(Float, default=0.0)
    min_stock = Column(Float, default=5.0)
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
    client_id = Column(Integer, nullable=True)
    client_name = Column(String, default="Mostrador / Público General")
    method = Column(String, default="efectivo")
    total = Column(Float, nullable=False)
    cash_received = Column(Float, default=0.0)
    change_given = Column(Float, default=0.0)
    items_json = Column(Text, default="[]")
    cashier_name = Column(String, default="Admin")
    created_at = Column(DateTime, default=datetime.now)


class Delivery(Base):
    __tablename__ = "deliveries"
    id = Column(Integer, primary_key=True, index=True)
    order_code = Column(String, unique=True, index=True)
    client_name = Column(String, nullable=False)
    phone = Column(String, nullable=False)
    address = Column(String, nullable=False)
    items_summary = Column(Text, nullable=False)
    amount = Column(Float, nullable=False)
    pay_with = Column(Float, default=0.0)
    driver = Column(String, default="Moto 1")
    status = Column(String, default="prep")
    created_at = Column(DateTime, default=datetime.now)
    transit_at = Column(DateTime, nullable=True)
    delivered_at = Column(DateTime, nullable=True)


class Expense(Base):
    __tablename__ = "expenses"
    id = Column(Integer, primary_key=True, index=True)
    concept = Column(String, nullable=False)
    category = Column(String, default="Insumos")
    amount = Column(Float, nullable=False)
    person = Column(String, default="Admin")
    created_at = Column(DateTime, default=datetime.now)


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    product_type = Column(String, nullable=False)
    phone = Column(String, default="")
    debt = Column(Float, default=0.0)
    due_date = Column(String, default="")


class FixedBill(Base):
    __tablename__ = "fixed_bills"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    amount = Column(Float, default=0.0)
    due_date = Column(String, nullable=False)
    paid = Column(Boolean, default=False)


class Merma(Base):
    __tablename__ = "mermas"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, nullable=False)
    product_name = Column(String, nullable=False)
    qty = Column(Float, nullable=False)
    reason = Column(String, default="Recorte / Grasa / Hueso")
    created_at = Column(DateTime, default=datetime.now)


class CashRegister(Base):
    __tablename__ = "cash_registers"
    id = Column(Integer, primary_key=True, index=True)
    reg_date = Column(String, unique=True, index=True)
    opening_fund = Column(Float, default=1500.0)
    closed = Column(Boolean, default=False)
    closed_at = Column(DateTime, nullable=True)
    closed_by = Column(String, default="")


Base.metadata.create_all(bind=engine)

# Migraciones automáticas suaves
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


# =====================================================================
# 3. ESQUEMAS DE VALIDACIÓN (PYDANTIC)
# =====================================================================
class UserCreate(BaseModel):
    username: str
    full_name: str
    role: str
    password: str


class UserUpdate(BaseModel):
    username: Optional[str] = None
    full_name: str
    role: str
    password: Optional[str] = None


class ProductCreate(BaseModel):
    name: str
    category: str
    unit: str = "kg"
    price: float
    stock: float
    min_stock: float = 5.0
    image_url: Optional[str] = ""


class ProductUpdate(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    unit: Optional[str] = None
    price: Optional[float] = None
    stock: Optional[float] = None
    min_stock: Optional[float] = None
    image_url: Optional[str] = None


class ClientCreate(BaseModel):
    name: str
    alias: Optional[str] = ""
    phone: str
    address: Optional[str] = ""
    birthday: Optional[str] = ""


class SaleItemIn(BaseModel):
    product_id: int
    name: str
    unit: str
    price: float
    qty: float


class SaleCreate(BaseModel):
    client_id: Optional[int] = None
    client_name: str = "Mostrador / Público General"
    method: str = "efectivo"
    cash_received: float = 0.0
    items: List[SaleItemIn]


class SaleCancelRequest(BaseModel):
    reason: Optional[str] = "Error de captura en producto o cobro"


class DeliveryCreate(BaseModel):
    client_name: str
    phone: str
    address: str
    items_summary: str
    amount: float
    pay_with: Optional[float] = 0.0
    driver: str = "Moto 1"


class ExpenseCreate(BaseModel):
    concept: str
    category: str
    amount: float


class SupplierCreate(BaseModel):
    name: str
    product_type: str
    phone: Optional[str] = ""
    debt: float = 0.0
    due_date: str


class FixedBillCreate(BaseModel):
    name: str
    amount: float
    due_date: str
    paid: bool = False


class FixedBillUpdate(BaseModel):
    name: str
    amount: float
    due_date: str
    paid: bool = False


class MermaCreate(BaseModel):
    product_id: int
    qty: float
    reason: str


class OpeningFundUpdate(BaseModel):
    reg_date: str
    opening_fund: float


# =====================================================================
# 4. INICIALIZACIÓN DE DATOS POR DEFECTO
# =====================================================================
def seed_initial_data(db: Session):
    if db.query(User).count() == 0:
        db.add_all([
            User(username="admin", full_name="Dueño / Administrador", role="admin", hashed_password=pwd_context.hash("yayis2026")),
            User(username="cajero1", full_name="Cajero Mostrador 1", role="cajero", hashed_password=pwd_context.hash("caja123")),
            User(username="reparto1", full_name="Repartidor Moto 1", role="reparto", hashed_password=pwd_context.hash("moto123")),
        ])
        db.commit()

    if db.query(Product).count() == 0:
        db.add_all([
            Product(name="Bistec de Res (Pulpa)", category="Res", unit="kg", price=195.0, stock=32.5, min_stock=8.0, image_url=""),
            Product(name="Diezmillo Sin Hueso", category="Res", unit="kg", price=215.0, stock=18.0, min_stock=6.0, image_url=""),
            Product(name="Carne Molida Especial", category="Res", unit="kg", price=165.0, stock=14.0, min_stock=5.0, image_url=""),
            Product(name="Costilla Cargada Res", category="Res", unit="kg", price=175.0, stock=4.2, min_stock=5.0, image_url=""),
            Product(name="Chuleta de Puerco", category="Puerco", unit="kg", price=128.0, stock=22.0, min_stock=6.0, image_url=""),
            Product(name="Chorizo Casero Yayis", category="Puerco", unit="kg", price=140.0, stock=11.5, min_stock=4.0, image_url=""),
            Product(name="Pechuga de Pollo s/Hueso", category="Pollo", unit="kg", price=135.0, stock=19.0, min_stock=6.0, image_url=""),
            Product(name="Pollo Asado Entero + Salsa", category="Asados", unit="pza", price=165.0, stock=15.0, min_stock=4.0, image_url=""),
            Product(name="Medio Pollo Asado", category="Asados", unit="pza", price=90.0, stock=12.0, min_stock=4.0, image_url=""),
            Product(name="Carbón Mezquite 3kg", category="Complementos", unit="pza", price=65.0, stock=20.0, min_stock=5.0, image_url=""),
        ])
        db.commit()

    if db.query(Client).count() == 0:
        today_md = datetime.now().strftime("%m-%d")
        db.add_all([
            Client(name="María Elena González", alias="La güera de la tienda", phone="5512345678", address="Av. Hidalgo 402, Centro", birthday=f"1988-{today_md}", debt=380.0),
            Client(name="Taquería El Güero", alias="Don Beto tacos", phone="5598765432", address="Calle Morelos 115", birthday="1982-11-04", debt=1250.0),
            Client(name="Carlos Mendoza", alias="El profe Carlos", phone="5544332211", address="Privada Roble 8", birthday="1995-07-19", debt=0.0),
        ])
        db.commit()

    if db.query(Supplier).count() == 0:
        db.add_all([
            Supplier(name="Rastro Frigorífico del Norte", product_type="Canales de Res y Puerco", phone="5511223344", debt=8450.0, due_date=(date.today() + timedelta(days=2)).isoformat()),
            Supplier(name="Avícola San Juan", product_type="Pollo Fresco Entero", phone="5566778899", debt=2100.0, due_date=(date.today() + timedelta(days=4)).isoformat()),
        ])
        db.commit()

    if db.query(FixedBill).count() == 0:
        db.add_all([
            FixedBill(name="Recibo Luz CFE (Cuartos Fríos)", amount=4850.0, due_date=(date.today() + timedelta(days=3)).isoformat(), paid=False),
            FixedBill(name="Renta Local Comercial", amount=9500.0, due_date=(date.today() + timedelta(days=11)).isoformat(), paid=False),
            FixedBill(name="Internet Fibra + Telefonía", amount=599.0, due_date=(date.today() - timedelta(days=2)).isoformat(), paid=True),
        ])
        db.commit()


# =====================================================================
# 5. APP FASTAPI Y DEPENDENCIAS DE SEGURIDAD
# =====================================================================
app = FastAPI(title="Carnicería Yayis POS & ERP")
app.mount("/static", StaticFiles(directory="static"), name="static")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


with SessionLocal() as db_init:
    seed_initial_data(db_init)


def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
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
        raise HTTPException(status_code=403, detail="Permiso denegado: Se requiere rol de Administrador.")
    return current_user


# =====================================================================
# 6. RUTAS DE NAVEGACIÓN, AUTENTICACIÓN Y SUBIDA DE FOTOS
# =====================================================================
@app.get("/")
def serve_spa():
    return FileResponse("static/index.html")


@app.post("/api/auth/login")
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username.strip().lower(), User.active == True).first()
    if not user or not pwd_context.verify(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Usuario o contraseña incorrectos")
    token = create_access_token({"sub": user.username, "role": user.role})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "full_name": user.full_name, "role": user.role}
    }


@app.get("/api/auth/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {"id": current_user.id, "username": current_user.username, "full_name": current_user.full_name, "role": current_user.role}


@app.post("/api/upload/product-image")
async def upload_product_image(file: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    content = await file.read()
    if len(content) > 4 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="La foto pesa más de 4MB. Elige una imagen más ligera.")

    mime = file.content_type or "image/jpeg"
    if not mime.startswith("image/"):
        mime = "image/jpeg"

    if DATABASE_URL:
        b64_str = base64.b64encode(content).decode("utf-8")
        return {"image_url": f"data:{mime};base64,{b64_str}"}

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in [".jpg", ".jpeg", ".png", ".webp", ".gif"]:
        ext = ".jpg"
    filename = f"prod_{uuid.uuid4().hex[:12]}{ext}"
    filepath = os.path.join("static", "uploads", filename)
    with open(filepath, "wb") as buffer:
        buffer.write(content)
    return {"image_url": f"/static/uploads/{filename}"}


# =====================================================================
# 7. USUARIOS Y PERMISOS (SOLO ADMIN)
# =====================================================================
@app.get("/api/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).all()
    return [{"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "active": u.active} for u in users]


@app.post("/api/users")
def create_user(payload: UserCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    uname = payload.username.strip().lower()
    if db.query(User).filter(User.username == uname).first():
        raise HTTPException(status_code=400, detail="Ese nombre de usuario ya existe")
    new_u = User(
        username=uname,
        full_name=payload.full_name.strip(),
        role=payload.role,
        hashed_password=pwd_context.hash(payload.password)
    )
    db.add(new_u)
    db.commit()
    db.refresh(new_u)
    return {"message": "Usuario creado exitosamente", "id": new_u.id}


@app.put("/api/users/{user_id}")
def update_user(user_id: int, payload: UserUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if payload.username is not None and payload.username.strip():
        new_uname = payload.username.strip().lower()
        if u.username == "admin" and new_uname != "admin":
            raise HTTPException(status_code=400, detail="El nombre de acceso 'admin' principal no se puede cambiar")
        existing = db.query(User).filter(User.username == new_uname, User.id != user_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Ese nombre de usuario ya está en uso por otra cuenta")
        u.username = new_uname

    if u.username == "admin" and payload.role != "admin":
        raise HTTPException(status_code=400, detail="El administrador principal debe conservar el rol de Administrador")

    u.full_name = payload.full_name.strip()
    u.role = payload.role

    if payload.password and payload.password.strip():
        if len(payload.password.strip()) < 4:
            raise HTTPException(status_code=400, detail="La nueva contraseña debe tener al menos 4 caracteres")
        u.hashed_password = pwd_context.hash(payload.password.strip())

    db.commit()
    return {"message": f"Usuario '{u.full_name}' actualizado correctamente"}


@app.delete("/api/users/{user_id}")
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if u.username == "admin":
        raise HTTPException(status_code=400, detail="No puedes eliminar el administrador principal")
    db.delete(u)
    db.commit()
    return {"message": "Usuario eliminado"}


# =====================================================================
# 8. PRODUCTOS E INVENTARIO
# =====================================================================
@app.get("/api/products")
def list_products(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Product).order_by(Product.id.asc()).all()


@app.post("/api/products")
def create_product(payload: ProductCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = Product(**payload.model_dump())
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod


@app.put("/api/products/{prod_id}")
def update_product(prod_id: int, payload: ProductUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    update_data = payload.model_dump(exclude_unset=True)
    for k, v in update_data.items():
        setattr(prod, k, v)
    db.commit()
    db.refresh(prod)
    return prod


@app.delete("/api/products/{prod_id}")
def delete_product(prod_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == prod_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    db.delete(prod)
    db.commit()
    return {"message": "Producto eliminado"}


@app.post("/api/mermas")
def register_merma(payload: MermaCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    prod = db.query(Product).filter(Product.id == payload.product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    prod.stock = max(0.0, round(prod.stock - payload.qty, 3))
    m = Merma(product_id=prod.id, product_name=prod.name, qty=payload.qty, reason=payload.reason)
    db.add(m)
    db.commit()
    return {"message": "Merma registrada y stock actualizado", "new_stock": prod.stock}


@app.get("/api/mermas")
def list_mermas(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Merma).order_by(Merma.id.desc()).limit(30).all()


# =====================================================================
# 9. CLIENTES Y FIADOS
# =====================================================================
@app.get("/api/clients")
def list_clients(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Client).order_by(Client.name.asc()).all()


@app.post("/api/clients")
def create_client(payload: ClientCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = Client(
        name=payload.name.strip(),
        alias=(payload.alias or "").strip(),
        phone=payload.phone.strip(),
        address=(payload.address or "").strip(),
        birthday=payload.birthday or "",
        debt=0.0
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
    db.commit()
    db.refresh(client)
    return client


@app.post("/api/clients/{client_id}/pay")
def pay_client_debt(client_id: int, amount: float, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client = db.query(Client).filter(Client.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Cliente no encontrado")
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Monto inválido")
    client.debt = max(0.0, round(client.debt - amount, 2))
    db.commit()
    return {"message": f"Abono de ${amount:.2f} registrado", "new_debt": client.debt}


# =====================================================================
# 10. VENTAS / TICKETS Y ENVÍOS A DOMICILIO
# =====================================================================
@app.post("/api/sales")
def create_sale(payload: SaleCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="El ticket está vacío")

    total = round(sum(item.price * item.qty for item in payload.items), 2)
    cash_rec = payload.cash_received if payload.method == "efectivo" else total
    change = max(0.0, round(cash_rec - total, 2)) if payload.method == "efectivo" else 0.0

    for item in payload.items:
        prod = db.query(Product).filter(Product.id == item.product_id).first()
        if prod:
            prod.stock = max(0.0, round(prod.stock - item.qty, 3))

    if payload.method == "credito" and payload.client_id:
        cli = db.query(Client).filter(Client.id == payload.client_id).first()
        if cli:
            cli.debt = round(cli.debt + total, 2)

    last_sale = db.query(Sale).order_by(Sale.id.desc()).first()
    next_num = 1001 + (last_sale.id if last_sale else 0)
    ticket_code = f"TK-{next_num}"

    sale = Sale(
        ticket_code=ticket_code,
        client_id=payload.client_id,
        client_name=payload.client_name,
        method=payload.method,
        total=total,
        cash_received=cash_rec,
        change_given=change,
        items_json=json.dumps([i.model_dump() for i in payload.items], ensure_ascii=False),
        cashier_name=current_user.full_name
    )
    db.add(sale)
    db.commit()
    db.refresh(sale)
    return sale


@app.post("/api/sales/{sale_id}/cancel")
def cancel_sale(sale_id: int, payload: SaleCancelRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    sale = db.query(Sale).filter(Sale.id == sale_id).first()
    if not sale:
        raise HTTPException(status_code=404, detail="Ticket o recibo no encontrado.")

    # 1. Restaurar inventario de cada producto vendido en ese ticket
    try:
        items = json.loads(sale.items_json or "[]")
        for it in items:
            pid = it.get("product_id")
            qty = float(it.get("qty") or 0)
            if pid and qty > 0:
                prod = db.query(Product).filter(Product.id == pid).first()
                if prod:
                    prod.stock = round(prod.stock + qty, 3)
    except Exception:
        pass

    # 2. Si fue nota de crédito / fiado, descontar esa deuda del cliente
    if sale.method == "credito" and sale.client_id:
        cli = db.query(Client).filter(Client.id == sale.client_id).first()
        if cli:
            cli.debt = max(0.0, round(cli.debt - sale.total, 2))

    # 3. Registrar bitácora informativa ($0.00 para no alterar gastos reales, pero queda historial)
    reason_txt = (payload.reason or "Error de captura").strip()
    audit_log = Expense(
        concept=f"[TICKET CANCELADO {sale.ticket_code}] {sale.client_name} (${sale.total:.2f} - {sale.method.upper()}) · Motivo: {reason_txt}",
        category="Cancelación Ticket",
        amount=0.0,
        person=admin.full_name
    )
    db.add(audit_log)
    db.delete(sale)
    db.commit()
    return {"message": f"Recibo {sale.ticket_code} cancelado, stock restaurado y totales actualizados."}


@app.get("/api/deliveries")
def list_deliveries(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Delivery).order_by(Delivery.id.desc()).all()


@app.post("/api/deliveries")
def create_delivery(payload: DeliveryCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if current_user.role == "reparto":
        raise HTTPException(status_code=403, detail="El rol de Repartidor es solo de lectura y no puede crear envíos.")
    last_deliv = db.query(Delivery).order_by(Delivery.id.desc()).first()
    next_num = 101 + (last_deliv.id if last_deliv else 0)
    pay_val = payload.pay_with if (payload.pay_with and payload.pay_with > 0) else payload.amount
    deliv = Delivery(
        order_code=f"DOM-{next_num}",
        client_name=payload.client_name,
        phone=payload.phone,
        address=payload.address,
        items_summary=payload.items_summary,
        amount=payload.amount,
        pay_with=pay_val,
        driver=payload.driver,
        status="prep",
        created_at=datetime.now()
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
    return {"message": "Estado de entrega actualizado", "status": deliv.status}


# =====================================================================
# 11. GASTOS, PROVEEDORES Y SERVICIOS FIJOS
# =====================================================================
@app.get("/api/expenses")
def list_expenses(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Expense).order_by(Expense.id.desc()).limit(50).all()


@app.post("/api/expenses")
def create_expense(payload: ExpenseCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exp = Expense(concept=payload.concept, category=payload.category, amount=payload.amount, person=current_user.full_name)
    db.add(exp)
    db.commit()
    db.refresh(exp)
    return exp


@app.get("/api/suppliers")
def list_suppliers(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Supplier).all()


@app.post("/api/suppliers")
def create_supplier(payload: SupplierCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sup = Supplier(**payload.model_dump())
    db.add(sup)
    db.commit()
    db.refresh(sup)
    return sup


@app.post("/api/suppliers/{sup_id}/pay")
def pay_supplier(sup_id: int, amount: float, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sup = db.query(Supplier).filter(Supplier.id == sup_id).first()
    if not sup:
        raise HTTPException(status_code=404, detail="Proveedor no encontrado")
    sup.debt = max(0.0, round(sup.debt - amount, 2))
    db.add(Expense(concept=f"Abono Proveedor: {sup.name}", category="Proveedores", amount=amount, person=current_user.full_name))
    db.commit()
    return {"message": "Abono a proveedor registrado", "new_debt": sup.debt}


@app.get("/api/bills")
def list_bills(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(FixedBill).all()


@app.post("/api/bills")
def create_bill(payload: FixedBillCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = FixedBill(
        name=payload.name.strip(),
        amount=payload.amount,
        due_date=payload.due_date,
        paid=payload.paid
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return bill


@app.put("/api/bills/{bill_id}")
def update_bill(bill_id: int, payload: FixedBillUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(FixedBill).filter(FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio fijo no encontrado")
    bill.name = payload.name.strip()
    bill.amount = payload.amount
    bill.due_date = payload.due_date
    bill.paid = payload.paid
    db.commit()
    db.refresh(bill)
    return bill


@app.delete("/api/bills/{bill_id}")
def delete_bill(bill_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(FixedBill).filter(FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio fijo no encontrado")
    db.delete(bill)
    db.commit()
    return {"message": "Servicio fijo eliminado"}


@app.post("/api/bills/{bill_id}/pay")
def pay_bill(bill_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = db.query(FixedBill).filter(FixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Servicio no encontrado")
    if not bill.paid:
        bill.paid = True
        db.add(Expense(concept=f"Pago Servicio: {bill.name}", category="Servicios Fijos", amount=bill.amount, person=current_user.full_name))
        db.commit()
    return {"message": f"Servicio '{bill.name}' marcado como pagado"}


# =====================================================================
# 11B. CORTE DE CAJA DIARIO Y ACUMULADO POR RANGO DE FECHAS
# =====================================================================
def _compute_day_cash_metrics(db: Session, target_date_str: str):
    reg = db.query(CashRegister).filter(CashRegister.reg_date == target_date_str).first()
    if not reg:
        reg = CashRegister(reg_date=target_date_str, opening_fund=1500.0, closed=False)
        db.add(reg)
        db.commit()
        db.refresh(reg)

    dt_start = datetime.strptime(target_date_str, "%Y-%m-%d")
    dt_end = dt_start + timedelta(days=1)

    sales = db.query(Sale).filter(Sale.created_at >= dt_start, Sale.created_at < dt_end).all()
    expenses = db.query(Expense).filter(Expense.created_at >= dt_start, Expense.created_at < dt_end).all()

    cash_sales = round(sum(s.total for s in sales if s.method == "efectivo"), 2)
    transfer_sales = round(sum(s.total for s in sales if s.method == "transferencia"), 2)
    credit_sales = round(sum(s.total for s in sales if s.method == "credito"), 2)
    total_sales = round(cash_sales + transfer_sales + credit_sales, 2)
    total_expenses = round(sum(e.amount for e in expenses), 2)
    expected_cash = round(reg.opening_fund + cash_sales - total_expenses, 2)

    return {
        "reg": reg,
        "sales_count": len(sales),
        "cash_sales": cash_sales,
        "transfer_sales": transfer_sales,
        "credit_sales": credit_sales,
        "total_sales": total_sales,
        "total_expenses": total_expenses,
        "expected_cash": expected_cash,
    }


@app.get("/api/cash-register")
def get_cash_register(
    reg_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    start_str = reg_date or date.today().isoformat()
    end_str = end_date or start_str
    if end_str < start_str:
        end_str = start_str

    dt_s = datetime.strptime(start_str, "%Y-%m-%d").date()
    dt_e = datetime.strptime(end_str, "%Y-%m-%d").date()
    num_days = (dt_e - dt_s).days + 1

    if num_days == 1:
        m = _compute_day_cash_metrics(db, start_str)
        reg = m["reg"]
        return {
            "reg_date": start_str,
            "end_date": end_str,
            "num_days": 1,
            "opening_fund": reg.opening_fund,
            "closed": reg.closed,
            "closed_by": reg.closed_by or "",
            "closed_at": reg.closed_at.isoformat() if reg.closed_at else None,
            "sales_count": m["sales_count"],
            "cash_sales": m["cash_sales"],
            "transfer_sales": m["transfer_sales"],
            "credit_sales": m["credit_sales"],
            "total_sales": m["total_sales"],
            "total_expenses": m["total_expenses"],
            "expected_cash": m["expected_cash"],
        }

    total_opening = 0.0
    total_sales_count = 0
    total_cash_sales = 0.0
    total_transfer_sales = 0.0
    total_credit_sales = 0.0
    total_all_sales = 0.0
    total_all_expenses = 0.0
    all_closed = True

    for i in range(num_days):
        cur_d = (dt_s + timedelta(days=i)).isoformat()
        m = _compute_day_cash_metrics(db, cur_d)
        reg = m["reg"]
        total_opening = round(total_opening + reg.opening_fund, 2)
        total_sales_count += m["sales_count"]
        total_cash_sales = round(total_cash_sales + m["cash_sales"], 2)
        total_transfer_sales = round(total_transfer_sales + m["transfer_sales"], 2)
        total_credit_sales = round(total_credit_sales + m["credit_sales"], 2)
        total_all_sales = round(total_all_sales + m["total_sales"], 2)
        total_all_expenses = round(total_all_expenses + m["total_expenses"], 2)
        if not reg.closed:
            all_closed = False

    expected_cash = round(total_opening + total_cash_sales - total_all_expenses, 2)
    return {
        "reg_date": start_str,
        "end_date": end_str,
        "num_days": num_days,
        "opening_fund": total_opening,
        "closed": all_closed,
        "closed_by": "",
        "closed_at": None,
        "sales_count": total_sales_count,
        "cash_sales": total_cash_sales,
        "transfer_sales": total_transfer_sales,
        "credit_sales": total_credit_sales,
        "total_sales": total_all_sales,
        "total_expenses": total_all_expenses,
        "expected_cash": expected_cash,
    }


@app.post("/api/cash-register/opening-fund")
def set_opening_fund(payload: OpeningFundUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reg = db.query(CashRegister).filter(CashRegister.reg_date == payload.reg_date).first()
    if not reg:
        reg = CashRegister(reg_date=payload.reg_date, opening_fund=payload.opening_fund)
        db.add(reg)
    else:
        reg.opening_fund = payload.opening_fund
    db.commit()
    return {"message": "Fondo inicial actualizado", "opening_fund": reg.opening_fund}


@app.post("/api/cash-register/close")
def close_cash_register(
    reg_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    start_str = reg_date or date.today().isoformat()
    end_str = end_date or start_str
    if end_str < start_str:
        end_str = start_str

    dt_s = datetime.strptime(start_str, "%Y-%m-%d").date()
    dt_e = datetime.strptime(end_str, "%Y-%m-%d").date()
    num_days = (dt_e - dt_s).days + 1
    now = datetime.now()

    for i in range(num_days):
        cur_d = (dt_s + timedelta(days=i)).isoformat()
        reg = db.query(CashRegister).filter(CashRegister.reg_date == cur_d).first()
        if not reg:
            reg = CashRegister(reg_date=cur_d, opening_fund=1500.0)
            db.add(reg)
        reg.closed = True
        reg.closed_at = now
        reg.closed_by = current_user.full_name

    db.commit()
    return get_cash_register(reg_date=start_str, end_date=end_str, current_user=current_user, db=db)


# =====================================================================
# 12. REPORTE ADMINISTRATIVO Y EJECUTIVO POR FECHAS
# =====================================================================
@app.get("/api/reports")
def get_reports(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    today_str = date.today().isoformat()
    s_date = start_date or today_str
    e_date = end_date or today_str

    dt_start = datetime.strptime(s_date, "%Y-%m-%d")
    dt_end = datetime.strptime(e_date, "%Y-%m-%d") + timedelta(days=1)

    sales = db.query(Sale).filter(Sale.created_at >= dt_start, Sale.created_at < dt_end).order_by(Sale.id.desc()).all()
    expenses = db.query(Expense).filter(Expense.created_at >= dt_start, Expense.created_at < dt_end).order_by(Expense.id.desc()).all()
    mermas = db.query(Merma).filter(Merma.created_at >= dt_start, Merma.created_at < dt_end).order_by(Merma.id.desc()).all()
    deliveries = db.query(Delivery).filter(Delivery.created_at >= dt_start, Delivery.created_at < dt_end).order_by(Delivery.id.desc()).all()

    total_sales = sum(s.total for s in sales)
    cash_sales = sum(s.total for s in sales if s.method == "efectivo")
    transfer_sales = sum(s.total for s in sales if s.method == "transferencia")
    credit_sales = sum(s.total for s in sales if s.method == "credito")
    total_expenses = sum(e.amount for e in expenses)

    return {
        "start_date": s_date,
        "end_date": e_date,
        "summary": {
            "total_sales": round(total_sales, 2),
            "cash_sales": round(cash_sales, 2),
            "transfer_sales": round(transfer_sales, 2),
            "credit_sales": round(credit_sales, 2),
            "total_expenses": round(total_expenses, 2),
            "net_profit": round(total_sales - total_expenses, 2),
            "tickets_count": len(sales),
            "deliveries_count": len(deliveries),
            "mermas_count": len(mermas)
        },
        "sales": [
            {
                "id": s.id,
                "ticket_code": s.ticket_code,
                "client_name": s.client_name,
                "method": s.method,
                "total": s.total,
                "cashier_name": s.cashier_name,
                "items_json": s.items_json,
                "created_at": s.created_at.isoformat() if s.created_at else ""
            } for s in sales
        ],
        "expenses": [
            {
                "id": e.id,
                "concept": e.concept,
                "category": e.category,
                "amount": e.amount,
                "person": e.person,
                "created_at": e.created_at.isoformat() if e.created_at else ""
            } for e in expenses
        ],
        "mermas": [
            {
                "id": m.id,
                "product_name": m.product_name,
                "qty": m.qty,
                "reason": m.reason,
                "created_at": m.created_at.isoformat() if m.created_at else ""
            } for m in mermas
        ],
        "deliveries": [
            {
                "id": d.id,
                "order_code": d.order_code,
                "client_name": d.client_name,
                "address": d.address,
                "amount": d.amount,
                "driver": d.driver,
                "status": d.status,
                "created_at": d.created_at.isoformat() if d.created_at else "",
                "transit_at": d.transit_at.isoformat() if d.transit_at else "",
                "delivered_at": d.delivered_at.isoformat() if d.delivered_at else ""
            } for d in deliveries
        ]
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
