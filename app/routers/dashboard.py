from fastapi import APIRouter, Depends, HTTPException

from ..config import get_settings
from ..db import User
from ..demo import reader_engine
from ..security import current_user
from ..target_db import run_read_only

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

PAID = "status <> 'cancelled'"

WIDGETS = [
    ("Doanh thu 12 tháng gần nhất", "area", "thang", "doanh_thu", f"""
        SELECT to_char(date_trunc('month', enrolled_at), 'YYYY-MM') AS thang, SUM(amount_vnd) AS doanh_thu
        FROM enrollments WHERE {PAID}
          AND enrolled_at >= date_trunc('month', CURRENT_DATE) - INTERVAL '11 months'
        GROUP BY 1 ORDER BY 1"""),
    ("Lượt ghi danh theo ngành", "horizontal_bar", "nganh", "luot_ghi_danh", f"""
        SELECT c.category AS nganh, COUNT(*) AS luot_ghi_danh
        FROM enrollments e JOIN courses c ON c.id = e.course_id WHERE e.{PAID}
        GROUP BY 1 ORDER BY 2 DESC"""),
    ("Học viên theo thành phố", "pie", "thanh_pho", "hoc_vien", """
        SELECT city AS thanh_pho, COUNT(*) AS hoc_vien FROM students GROUP BY 1 ORDER BY 2 DESC"""),
    ("Top 5 khóa học theo doanh thu", "horizontal_bar", "khoa_hoc", "doanh_thu", f"""
        SELECT c.name AS khoa_hoc, SUM(e.amount_vnd) AS doanh_thu
        FROM enrollments e JOIN courses c ON c.id = e.course_id WHERE e.{PAID}
        GROUP BY 1 ORDER BY 2 DESC LIMIT 5"""),
]

KPIS = [
    ("Tổng doanh thu (VND)", f"SELECT SUM(amount_vnd) FROM enrollments WHERE {PAID}"),
    ("Học viên", "SELECT COUNT(*) FROM students"),
    ("Lượt ghi danh", f"SELECT COUNT(*) FROM enrollments WHERE {PAID}"),
    ("Khóa học", "SELECT COUNT(*) FROM courses"),
]


@router.get("/overview")
def overview(user: User = Depends(current_user)):
    if not get_settings().demo_db_name:
        raise HTTPException(404, "Dữ liệu mẫu đang tắt")
    engine = reader_engine()
    try:
        kpis = []
        for label, sql in KPIS:
            columns, rows, _ = run_read_only(engine, sql)
            kpis.append({"label": label, "value": rows[0][columns[0]] or 0})
        charts = []
        for title, kind, x, y, sql in WIDGETS:
            _, rows, _ = run_read_only(engine, sql)
            charts.append({"type": kind, "title": title, "x": x, "y": y, "rows": rows})
        return {"kpis": kpis, "charts": charts}
    finally:
        engine.dispose()
