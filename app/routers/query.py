import json
import logging

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..agent.graph import build_graph
from ..agent.llm import get_llm
from ..db import User, get_db
from ..security import current_user
from ..target_db import engine_for, get_database_schema
from .connections import owned_connection

router = APIRouter(prefix="/api/query", tags=["query"])
logger = logging.getLogger(__name__)


class QueryIn(BaseModel):
    connection_id: int
    question: str = Field(min_length=1, max_length=2000)


@router.post("")
def query(body: QueryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Trả về NDJSON: mỗi bước của agent một dòng, dòng cuối là kết quả hoặc lỗi."""
    connection = owned_connection(body.connection_id, user, db)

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


def _line(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False) + "\n"
