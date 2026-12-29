import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..agent.graph import build_graph
from ..agent.llm import get_llm
from ..config import get_settings
from ..db import User, get_db
from ..rate_limit import query_limiter
from ..security import current_user
from ..target_db import engine_for, get_database_schema
from .connections import owned_connection

router = APIRouter(prefix="/api/query", tags=["query"])
logger = logging.getLogger(__name__)
audit_logger = logging.getLogger("audit")


class QueryIn(BaseModel):
    connection_id: int
    question: str = Field(min_length=1, max_length=2000)


@router.post("")
def query(body: QueryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Trả về NDJSON: mỗi bước của agent một dòng, dòng cuối là kết quả hoặc lỗi."""
    connection = owned_connection(body.connection_id, user, db)
    wait = query_limiter.retry_after(user.id, get_settings().query_rate_per_minute)
    if wait:
        _audit("rate_limited", user.id, connection.id)
        raise HTTPException(429, f"Bạn hỏi quá nhanh, hãy thử lại sau {wait} giây", {"Retry-After": str(wait)})
    _audit("question", user.id, connection.id, question=body.question)

    def stream():
        engine = None
        try:
            llm = get_llm()
            engine = engine_for(connection)
            yield _line({"type": "step", "step": "load_schema"})
            schema = get_database_schema(engine)
            graph = build_graph(llm, engine, connection.db_type, schema, connection.description)
            state: dict = {}
            for update in graph.stream({"question": body.question, "attempts": 0}, stream_mode="updates"):
                for node, values in update.items():
                    state.update(values or {})
                    if node == "execute_sql":
                        _audit(
                            "sql_failed" if state.get("sql_error") else "sql_executed",
                            user.id,
                            connection.id,
                            sql=state.get("sql_query", ""),
                            error=state.get("sql_error", ""),
                        )
                    yield _line({"type": "step", "step": node})
            yield _line(
                {
                    "type": "result",
                    "answer": state.get("answer", ""),
                    "sql": state.get("sql_query", ""),
                    "columns": state.get("columns", []),
                    "rows": state.get("rows", []),
                    "truncated": state.get("truncated", False),
                    "dashboard": state.get("dashboard"),
                }
            )
        except Exception as error:
            logger.exception("Agent query failed")
            yield _line({"type": "error", "message": str(error)[:500]})
        finally:
            if engine:
                engine.dispose()

    return StreamingResponse(stream(), media_type="application/x-ndjson")


def _audit(event: str, user_id: int, connection_id: int, **fields: str) -> None:
    # Ghi dạng JSON để nội dung người dùng nhập không giả được thêm dòng log. Không ghi kết quả truy vấn.
    audit_logger.info(_line({"event": event, "user": user_id, "connection": connection_id, **fields}).rstrip())


def _line(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False) + "\n"
