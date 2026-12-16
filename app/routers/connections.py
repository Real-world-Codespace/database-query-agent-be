from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..db import Connection, User, get_db
from ..security import current_user, encrypt
from ..target_db import build_engine

router = APIRouter(prefix="/api/connections", tags=["connections"])


class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    db_type: Literal["postgresql", "mysql"] = "postgresql"
    host: str = Field(min_length=1, max_length=255)
    port: int = Field(ge=1, le=65535)
    database: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(max_length=256)
    description: str = Field(default="", max_length=4000)


def serialize(c: Connection) -> dict:
    # Không bao giờ trả mật khẩu về trình duyệt
    fields = ("id", "name", "db_type", "host", "port", "database", "username", "description")
    return {field: getattr(c, field) for field in fields}


def owned_connection(connection_id: int, user: User, db: Session) -> Connection:
    connection = db.get(Connection, connection_id)
    if not connection or connection.user_id != user.id:
        raise HTTPException(404, "Không tìm thấy kết nối")
    return connection


def check_connection(body: ConnectionIn) -> None:
    engine = build_engine(body.db_type, body.host, body.port, body.database, body.username, body.password)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as error:
        message = str(getattr(error, "orig", error)).strip().splitlines()[0]
        raise HTTPException(400, f"Không kết nối được: {message[:300]}")
    finally:
        engine.dispose()


@router.get("")
def list_connections(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Connection).where(Connection.user_id == user.id).order_by(Connection.id))
    return [serialize(c) for c in rows]


@router.post("/test")
def test_connection(body: ConnectionIn, user: User = Depends(current_user)):
    check_connection(body)
    return {"ok": True}


@router.post("", status_code=201)
def create_connection(
    body: ConnectionIn, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    check_connection(body)
    data = body.model_dump(exclude={"password"})
    connection = Connection(user_id=user.id, password_encrypted=encrypt(body.password), **data)
    db.add(connection)
    db.commit()
    return serialize(connection)


@router.delete("/{connection_id}", status_code=204)
def delete_connection(
    connection_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    db.delete(owned_connection(connection_id, user, db))
    db.commit()
