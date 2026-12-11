import os, secrets, uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import bcrypt, jwt
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import (create_engine, select, func, text, ForeignKey, BigInteger, DateTime,
                        UniqueConstraint, CheckConstraint, JSON)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column as col, Session

URL = os.getenv("DATABASE_URL", "postgresql://wallet:wallet@localhost:5432/wallet")
engine = create_engine("postgresql+psycopg://" + URL.split("://", 1)[1], pool_pre_ping=True)
SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)
PENDING, POSTED, FAILED, SIM = "PROVIDER_PENDING", "LEDGER_POSTED", "FAILED", "SETTLEMENT_SIMULATED_ONLY"
now = lambda: datetime.now(timezone.utc)

class Base(DeclarativeBase): pass
def pk(): return col(primary_key=True)
def fk(t, **kw): return col(ForeignKey(t), **kw)
def stamp(): return col(DateTime(timezone=True), default=now)

class Role(Base):
    __tablename__ = "roles"; name: Mapped[str] = pk()
class User(Base):
    __tablename__ = "users"; id: Mapped[int] = pk(); identifier: Mapped[str] = col(unique=True)
    name: Mapped[str]; password_hash: Mapped[str]; role: Mapped[str] = fk("roles.name")
    token_version: Mapped[int] = col(default=0)
class Customer(Base):
    __tablename__ = "customers"; user_id: Mapped[int] = fk("users.id", primary_key=True); mobile: Mapped[str] = col(unique=True)
class Merchant(Base):
    __tablename__ = "merchants"; user_id: Mapped[int] = fk("users.id", primary_key=True)
    code: Mapped[str] = col(unique=True); pos_status: Mapped[str] = col(default="ONLINE")
class Wallet(Base):
    __tablename__ = "wallets"; id: Mapped[int] = pk(); customer_id: Mapped[int] = fk("customers.user_id", unique=True)
    opening: Mapped[int] = col(BigInteger); balance: Mapped[int] = col(BigInteger)
    __table_args__ = (CheckConstraint("balance >= 0"),)
class Category(Base):
    __tablename__ = "payment_categories"; name: Mapped[str] = pk()
class Txn(Base):
    __tablename__ = "transactions"; id: Mapped[int] = pk()
    customer_id: Mapped[int] = fk("customers.user_id"); merchant_id: Mapped[int] = fk("merchants.user_id")
    category: Mapped[str] = fk("payment_categories.name"); amount: Mapped[int] = col(BigInteger)
    status: Mapped[str] = col(default=PENDING); request_id: Mapped[str]; created_at: Mapped[datetime] = stamp()
    __table_args__ = (UniqueConstraint("customer_id", "request_id"), CheckConstraint("amount > 0"))
class Ledger(Base):
    __tablename__ = "ledger_entries"; id: Mapped[int] = pk(); txn_id: Mapped[int] = fk("transactions.id")
    account: Mapped[str]; debit: Mapped[int] = col(BigInteger, default=0); credit: Mapped[int] = col(BigInteger, default=0)
    description: Mapped[str]; created_at: Mapped[datetime] = stamp()
    __table_args__ = (UniqueConstraint("txn_id", "account"),)
class Batch(Base):
    __tablename__ = "settlement_batches"; id: Mapped[int] = pk(); ref: Mapped[str] = col(unique=True)
    merchant_id: Mapped[int] = fk("merchants.user_id"); amount: Mapped[int] = col(BigInteger)
    status: Mapped[str] = col(default=SIM); created_at: Mapped[datetime] = stamp()
class Item(Base):
    __tablename__ = "settlement_transactions"; txn_id: Mapped[int] = fk("transactions.id", primary_key=True)
    batch_id: Mapped[int] = fk("settlement_batches.id")
class Recon(Base):
    __tablename__ = "reconciliations"; id: Mapped[int] = pk(); statuses: Mapped[list] = col(JSON)
    issues: Mapped[list] = col(JSON); created_at: Mapped[datetime] = stamp()

def seed():
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(1)")); Base.metadata.create_all(c)
        db = Session(bind=c, join_transaction_mode="create_savepoint")
        if db.scalar(select(User.id).limit(1)): return
        db.add_all([Role(name=r) for r in ("customer", "merchant", "admin")] + [Category(name=n) for n in ("Food", "Water")]); db.flush()
        def user(i, n, p, r):
            u = User(identifier=i, name=n, role=r, password_hash=bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode())
            db.add(u); db.flush(); return u.id
        cid = user("+231770000001", "Demo Customer", "1234", "customer")
        mid = user("mer_demo_001", "Market Stall", "1234", "merchant")
        user("admin", "Demo Admin", "admin123", "admin")
        db.add_all([Customer(user_id=cid, mobile="+231770000001"), Merchant(user_id=mid, code="mer_demo_001")]); db.flush()
        db.add(Wallet(customer_id=cid, opening=500000, balance=500000)); db.commit()

app = FastAPI(title="Wallet Simulator", on_startup=[seed])
def get_db():
    with Session(engine) as db: yield db

def auth(role):
    def dep(authorization: str = Header(""), db: Session = Depends(get_db)):
        try:
            data = jwt.decode(authorization.removeprefix("Bearer "), SECRET, algorithms=["HS256"])
            u = db.get(User, int(data["sub"]))
            assert u and u.token_version == data["v"]
        except Exception: raise HTTPException(401, "Session expired. Log in again.")
        if role and u.role != role: raise HTTPException(403, "Access denied")
        return u
    return dep

class Login(BaseModel): identifier: str; password: str
class Pay(BaseModel): merchant_id: int; amount: str; category: str; request_id: uuid.UUID

@app.post("/api/login")
def login(b: Login, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.identifier == b.identifier.strip()))
    if not u or not bcrypt.checkpw(b.password.encode()[:72], u.password_hash.encode()):
        raise HTTPException(401, "Invalid identifier or PIN/password")
    token = jwt.encode({"sub": str(u.id), "v": u.token_version, "exp": now() + timedelta(hours=2)}, SECRET, "HS256")
    return {"token": token, "role": u.role}

@app.post("/api/logout")
def logout(u=Depends(auth(None)), db: Session = Depends(get_db)):
    db.get(User, u.id).token_version += 1; db.commit(); return {}

def money(v): return f"{Decimal(v) / 100:.2f}"
def txns(db, *where):
    names = dict(db.execute(select(User.id, User.name)).all())
    refs = dict(db.execute(select(Item.txn_id, Batch.ref).join(Batch, Batch.id == Item.batch_id)).all())
    return [dict(id=t.id, ref=f"TXN-{t.id:06}", customer=names[t.customer_id], merchant=names[t.merchant_id],
                 amount=money(t.amount), category=t.category, date=t.created_at, status=t.status,
                 settlement=refs.get(t.id, "Pending settlement" if t.status == POSTED else "-"))
            for t in db.scalars(select(Txn).where(*where).order_by(Txn.id.desc()))]
def total(rows, status=POSTED): return money(sum(Decimal(r["amount"]) * 100 for r in rows if r["status"] == status))
def counts(rows): return {"Transactions": len(rows), **{k: sum(r["status"] == s for r in rows) for k, s in (("Successful", POSTED), ("Pending", PENDING), ("Failed", FAILED))}}
def payable(rows): return money(sum(Decimal(r["amount"]) * 100 for r in rows if r["settlement"] == "Pending settlement"))
def batches(db, *where):
    names = dict(db.execute(select(User.id, User.name)).all())
    return [dict(reference=b.ref, merchant=names[b.merchant_id], amount=money(b.amount), status=b.status, date=b.created_at)
            for b in db.scalars(select(Batch).where(*where).order_by(Batch.id.desc()))]
def reserved(db, cid): return int(db.scalar(select(func.coalesce(func.sum(Txn.amount), 0)).where(Txn.customer_id == cid, Txn.status == PENDING)))

@app.get("/api/customer")
def customer(u=Depends(auth("customer")), db: Session = Depends(get_db)):
    w = db.scalar(select(Wallet).where(Wallet.customer_id == u.id)); rows = txns(db, Txn.customer_id == u.id)
    return dict(name=u.name, account=db.get(Customer, u.id).mobile, wallet_id=f"WAL-{w.id:05}",
        cards={"Wallet balance (LRD)": money(w.balance), "Available to spend": money(w.balance - reserved(db, u.id)), **counts(rows)},
        merchants=[dict(id=m, name=n) for m, n in db.execute(select(User.id, User.name).where(User.role == "merchant"))],
        categories=list(db.scalars(select(Category.name))), transactions=rows)

@app.post("/api/customer/payments", status_code=201)
def pay(b: Pay, u=Depends(auth("customer")), db: Session = Depends(get_db)):
    try:
        a = Decimal(b.amount.strip())
        assert a.is_finite() and 0 < a <= 10**9 and a == a.quantize(Decimal("0.01"))
    except (InvalidOperation, AssertionError): raise HTTPException(422, "Enter a positive amount with up to 2 decimals")
    if not db.get(Merchant, b.merchant_id) or not db.get(Category, b.category): raise HTTPException(422, "Choose a valid merchant and category")
    w = db.scalar(select(Wallet).where(Wallet.customer_id == u.id).with_for_update())
    old = db.scalar(select(Txn).where(Txn.customer_id == u.id, Txn.request_id == str(b.request_id)))
    if old: return {"id": old.id}
    if int(a * 100) > w.balance - reserved(db, u.id): raise HTTPException(422, "Amount exceeds available balance")
    t = Txn(customer_id=u.id, merchant_id=b.merchant_id, category=b.category, amount=int(a * 100), request_id=str(b.request_id))
    db.add(t); db.commit(); return {"id": t.id}

@app.get("/api/merchant")
def merchant(u=Depends(auth("merchant")), db: Session = Depends(get_db)):
    m = db.get(Merchant, u.id); rows = txns(db, Txn.merchant_id == u.id)
    return dict(name=u.name, account=m.code, pos=m.pos_status, categories=list(db.scalars(select(Category.name))),
        cards={"Payable (LRD)": payable(rows), "Total incoming (all statuses)": money(sum(Decimal(r["amount"]) * 100 for r in rows)), "Total posted": total(rows), **counts(rows)},
        transactions=rows, settlements=batches(db, Batch.merchant_id == u.id))

@app.get("/api/admin")
def admin(u=Depends(auth("admin")), db: Session = Depends(get_db)):
    rows = txns(db); entries = list(db.scalars(select(Ledger).order_by(Ledger.id.desc())))
    users = list(db.scalars(select(User))); done = batches(db)
    return dict(name=u.name, account="Operations",
        cards={"Customers": sum(x.role == "customer" for x in users), "Merchants": sum(x.role == "merchant" for x in users),
               **counts(rows), "Posted volume (LRD)": total(rows), "Merchant payable": payable(rows),
               "Settlement batches": len(done), "Settled (simulated)": money(sum(Decimal(b["amount"]) * 100 for b in done))},
        people=[dict(name=x.name, identifier=x.identifier, role=x.role) for x in users if x.role != "admin"],
        transactions=rows, settlements=done,
        ledger_status="BALANCED" if sum(e.debit for e in entries) == sum(e.credit for e in entries) else "UNBALANCED",
        ledger=[dict(id=e.id, transaction=f"TXN-{e.txn_id:06}", account=e.account, debit=money(e.debit), credit=money(e.credit), date=e.created_at, description=e.description) for e in entries],
        reconciliations=[dict(id=r.id, date=r.created_at, result=", ".join(r.statuses), issues="; ".join(r.issues) or "None") for r in db.scalars(select(Recon).order_by(Recon.id.desc()))])

@app.post("/api/admin/transactions/{tid}/{result}")
def process(tid: int, result: str, u=Depends(auth("admin")), db: Session = Depends(get_db)):
    if result not in ("success", "fail"): raise HTTPException(404, "Unknown action")
    t = db.get(Txn, tid, with_for_update=True)
    if not t: raise HTTPException(404, "Transaction not found")
    if t.status != PENDING: raise HTTPException(409, "Transaction was already processed")
    if result == "success":
        w = db.scalar(select(Wallet).where(Wallet.customer_id == t.customer_id).with_for_update())
        if w.balance < t.amount: raise HTTPException(409, "Insufficient wallet balance")
        w.balance -= t.amount; t.status = POSTED
        d = f"Payment TXN-{t.id:06}"
        db.add_all([Ledger(txn_id=t.id, account=f"WALLET:{w.id}", debit=t.amount, description=d),
                    Ledger(txn_id=t.id, account=f"PAYABLE:{t.merchant_id}", credit=t.amount, description=d)])
    else: t.status = FAILED
    db.commit(); return {"status": t.status}

@app.post("/api/admin/settlements")
def settle(u=Depends(auth("admin")), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Txn).where(Txn.status == POSTED, Txn.id.not_in(select(Item.txn_id))).with_for_update()))
    if not rows: raise HTTPException(409, "No eligible transactions to settle")
    try:
        for mid in {t.merchant_id for t in rows}:
            mine = [t for t in rows if t.merchant_id == mid]
            b = Batch(ref=f"SET-{uuid.uuid4().hex[:10].upper()}", merchant_id=mid, amount=sum(t.amount for t in mine))
            db.add(b); db.flush(); db.add_all([Item(txn_id=t.id, batch_id=b.id) for t in mine])
        db.commit()
    except IntegrityError: raise HTTPException(409, "These transactions were already settled")
    return {"settled": len(rows)}

@app.post("/api/admin/reconciliations")
def reconcile(u=Depends(auth("admin")), db: Session = Depends(get_db)):
    db.connection(execution_options={"isolation_level": "REPEATABLE READ"}) if not db.in_transaction() else None
    db.execute(text("LOCK TABLE transactions, wallets, ledger_entries, settlement_batches, settlement_transactions IN SHARE MODE"))
    issues = []; ts = {t.id: t for t in db.scalars(select(Txn))}
    for t in ts.values():
        es = list(db.scalars(select(Ledger).where(Ledger.txn_id == t.id)))
        got = sorted((e.account.split(":")[0], e.debit, e.credit) for e in es)
        want = [("PAYABLE", 0, t.amount), ("WALLET", t.amount, 0)] if t.status == POSTED else []
        if got != want: issues.append(f"TXN-{t.id:06}: ledger does not match status/amount")
    for w in db.scalars(select(Wallet)):
        spent = sum(t.amount for t in ts.values() if t.customer_id == w.customer_id and t.status == POSTED)
        if w.balance != w.opening - spent: issues.append(f"WAL-{w.id:05}: balance mismatch")
    for b in db.scalars(select(Batch)):
        its = [ts[i] for i in db.scalars(select(Item.txn_id).where(Item.batch_id == b.id))]
        if b.amount != sum(t.amount for t in its) or any(t.status != POSTED or t.merchant_id != b.merchant_id for t in its):
            issues.append(f"{b.ref}: batch mismatch")
    statuses = ["MISMATCH"] if issues else ["MATCHED", "BALANCED", "SIMULATED_ONLY"]
    db.add(Recon(statuses=statuses, issues=issues)); db.commit()
    return {"statuses": statuses, "issues": issues}

DIST = Path(__file__).parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"))
    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/"): raise HTTPException(404)
        return FileResponse(DIST / "index.html")
