import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import select

from .config import get_settings
from .db import Base, SessionLocal, User, engine
from .demo import setup_demo
from .routers import auth, connections, dashboard, query
from .security import hash_password

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        # Không có đăng ký: user duy nhất được tạo sẵn từ biến môi trường
        admin = db.scalar(select(User).where(User.username == settings.admin_username))
        if not admin:
            admin = User(username=settings.admin_username, password_hash=hash_password(settings.admin_password))
            db.add(admin)
            db.commit()
        setup_demo(db, admin)
    yield


app = FastAPI(title="Cybersoft DAG API", lifespan=lifespan)
for module in (auth, connections, query, dashboard):
    app.include_router(module.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}
