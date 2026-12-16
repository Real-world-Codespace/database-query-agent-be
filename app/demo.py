"""Tạo database mẫu (trung tâm đào tạo, dữ liệu giả) và một user chỉ đọc để Agent truy vấn."""

import random
import re
from datetime import date, timedelta

from sqlalchemy import create_engine, make_url, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .config import get_settings
from .db import Connection, User
from .security import encrypt

READER = "demo_reader"
CONNECTION_NAME = "Demo - Trung tâm đào tạo"

SCHEMA = """
CREATE TABLE courses (
    id SERIAL PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL, tuition_vnd BIGINT NOT NULL
);
CREATE TABLE students (
    id SERIAL PRIMARY KEY, full_name TEXT NOT NULL, city TEXT NOT NULL, registered_at DATE NOT NULL
);
CREATE TABLE enrollments (
    id SERIAL PRIMARY KEY,
    student_id INT NOT NULL REFERENCES students(id),
    course_id INT NOT NULL REFERENCES courses(id),
    enrolled_at DATE NOT NULL,
    amount_vnd BIGINT NOT NULL,
    status TEXT NOT NULL,
    final_score NUMERIC(4,1)
);
COMMENT ON TABLE courses IS 'Các khóa học của trung tâm';
COMMENT ON TABLE students IS 'Học viên';
COMMENT ON TABLE enrollments IS 'Lượt ghi danh; doanh thu = amount_vnd của các dòng status <> cancelled';
COMMENT ON COLUMN enrollments.status IS 'studying | completed | cancelled';
COMMENT ON COLUMN enrollments.final_score IS 'Điểm cuối khóa 0-10, chỉ có khi completed';
"""

COURSES = [
    ("Front End React", "Lập trình Web", 12_000_000),
    ("Back End Java Spring", "Lập trình Web", 14_000_000),
    ("Back End NodeJS", "Lập trình Web", 13_000_000),
    ("Full Stack", "Lập trình Web", 24_000_000),
    ("Mobile React Native", "Lập trình Mobile", 11_000_000),
    ("Mobile Flutter", "Lập trình Mobile", 11_500_000),
    ("Data Analyst", "Dữ liệu & AI", 10_000_000),
    ("AI Engineer", "Dữ liệu & AI", 18_000_000),
    ("Manual & Auto Testing", "Kiểm thử", 9_000_000),
    ("DevOps", "Hạ tầng", 15_000_000),
]


def _db_url(database: str, username: str | None = None, password: str | None = None):
    url = make_url(get_settings().database_url).set(database=database)
    if username:
        url = url.set(username=username, password=password)
    return url


def reader_engine() -> Engine:
    settings = get_settings()
    return create_engine(_db_url(settings.demo_db_name, READER, settings.demo_reader_password))


def setup_demo(db: Session, admin: User) -> None:
    settings = get_settings()
    name, password = settings.demo_db_name, settings.demo_reader_password
    if not name:
        return
    # Hai giá trị này được ghép vào câu DDL nên chỉ chấp nhận ký tự an toàn
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", name) or not re.fullmatch(r"[A-Za-z0-9_\-]{8,}", password):
        raise RuntimeError("DEMO_DB_NAME / DEMO_READER_PASSWORD không hợp lệ (mật khẩu >= 8 ký tự chữ, số, _ -)")

    server = create_engine(get_settings().database_url, isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            conn.exec_driver_sql(f'CREATE DATABASE "{name}"')
        verb = "ALTER" if conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :n"), {"n": READER}) else "CREATE"
        conn.exec_driver_sql(f"{verb} ROLE {READER} LOGIN PASSWORD '{password}'")
    server.dispose()

    owner = create_engine(_db_url(name))
    with owner.begin() as conn:
        if not conn.scalar(text("SELECT to_regclass('public.enrollments')")):
            conn.exec_driver_sql(SCHEMA)
            _seed(conn)
        conn.exec_driver_sql(f"GRANT SELECT ON ALL TABLES IN SCHEMA public TO {READER}")
    owner.dispose()

    url = make_url(settings.database_url)
    existing = db.scalar(
        select(Connection).where(Connection.user_id == admin.id, Connection.name == CONNECTION_NAME)
    )
    connection = existing or Connection(user_id=admin.id, name=CONNECTION_NAME)
    connection.db_type = "postgresql"
    connection.host, connection.port = url.host, url.port or 5432
    connection.database, connection.username = name, READER
    connection.password_encrypted = encrypt(password)
    connection.description = "Dữ liệu mẫu (giả) của một trung tâm đào tạo lập trình."
    db.add(connection)
    db.commit()


def _seed(conn) -> None:
    rng = random.Random(42)
    today = date.today()
    conn.execute(
        text("INSERT INTO courses (name, category, tuition_vnd) VALUES (:name, :category, :fee)"),
        [{"name": n, "category": c, "fee": f} for n, c, f in COURSES],
    )
    family = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Võ", "Đặng", "Bùi"]
    given = ["An", "Bình", "Chi", "Dũng", "Giang", "Hà", "Khánh", "Linh", "Minh", "Nam", "Phương", "Quân", "Thảo", "Vy"]
    cities = (["TP. Hồ Chí Minh", "Hà Nội", "Đà Nẵng", "Cần Thơ", "Bình Dương"], [45, 25, 15, 8, 7])
    students, enrollments = [], []
    for student_id in range(1, 601):
        joined = today - timedelta(days=int(rng.triangular(0, 720, 0)))
        students.append({
            "name": f"{rng.choice(family)} {rng.choice(given)}",
            "city": rng.choices(*cities)[0],
            "joined": joined,
        })
        for course_id in rng.sample(range(1, len(COURSES) + 1), rng.choices([1, 2], [75, 25])[0]):
            age = (today - joined).days
            status = "cancelled" if rng.random() < 0.07 else ("completed" if age > 180 else "studying")
            enrollments.append({
                "student": student_id,
                "course": course_id,
                "at": joined,
                "amount": int(COURSES[course_id - 1][2] * rng.choice([1, 1, 0.9, 0.8])),
                "status": status,
                "score": round(min(10, max(4, rng.gauss(7.8, 1.1))), 1) if status == "completed" else None,
            })
    conn.execute(
        text("INSERT INTO students (full_name, city, registered_at) VALUES (:name, :city, :joined)"), students
    )
    conn.execute(
        text(
            "INSERT INTO enrollments (student_id, course_id, enrolled_at, amount_vnd, status, final_score) "
            "VALUES (:student, :course, :at, :amount, :status, :score)"
        ),
        enrollments,
    )
