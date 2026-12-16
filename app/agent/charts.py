"""Biến kết quả truy vấn thành đặc tả dashboard. Mọi con số đều tính từ dữ liệu, không lấy từ LLM."""

from typing import Literal

from pydantic import BaseModel, Field

ChartType = Literal["bar", "horizontal_bar", "line", "area", "pie"]


class KpiSpec(BaseModel):
    label: str = Field(description="Short label in the user's language")
    column: str = Field(description="Numeric column of the result")
    aggregation: Literal["sum", "avg", "max", "min"]


class ChartSpec(BaseModel):
    type: ChartType
    title: str
    x: str = Field(description="Column used for categories or time")
    y: str = Field(description="One numeric column to plot")


class DashboardSpec(BaseModel):
    title: str
    kpis: list[KpiSpec] = Field(description="0 to 4 headline numbers")
    charts: list[ChartSpec] = Field(description="0 to 3 charts")


def numeric_columns(columns: list[str], rows: list[dict]) -> list[str]:
    result = []
    for column in columns:
        values = [row[column] for row in rows if row[column] is not None]
        if values and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
            result.append(column)
    return result


def fallback_spec(question: str, columns: list[str], rows: list[dict]) -> DashboardSpec:
    numbers = numeric_columns(columns, rows)
    measures = [c for c in numbers if not c.lower().endswith("id")]
    labels = [c for c in columns if c not in numbers] or [c for c in columns if c not in measures]
    charts = []
    if measures and labels and len(rows) > 1:
        is_time = any(word in labels[0].lower() for word in ("date", "month", "year", "thang", "ngay"))
        charts.append(
            ChartSpec(type="line" if is_time else "bar", title=measures[0], x=labels[0], y=measures[0])
        )
    kpis = [KpiSpec(label=c, column=c, aggregation="sum") for c in measures[:3]]
    return DashboardSpec(title=question[:80], kpis=kpis, charts=charts)


def build_dashboard(spec: DashboardSpec, columns: list[str], rows: list[dict]) -> dict:
    """Bỏ những KPI/biểu đồ tham chiếu cột không tồn tại hoặc không phải số."""
    numbers = set(numeric_columns(columns, rows))
    kpis = []
    for kpi in spec.kpis[:4]:
        if kpi.column not in numbers:
            continue
        values = [row[kpi.column] for row in rows if row[kpi.column] is not None]
        value = {
            "sum": sum,
            "avg": lambda v: sum(v) / len(v),
            "max": max,
            "min": min,
        }[kpi.aggregation](values)
        kpis.append({"label": kpi.label, "value": round(value, 2), "aggregation": kpi.aggregation})

    charts = []
    for chart in spec.charts[:3]:
        if chart.x not in columns or chart.y not in numbers or chart.x == chart.y or len(rows) < 2:
            continue
        kind = chart.type
        # Biểu đồ tròn chỉ dễ đọc khi ít phần và không có giá trị âm
        if kind == "pie" and (len(rows) > 6 or any((row[chart.y] or 0) < 0 for row in rows)):
            kind = "horizontal_bar"
        charts.append({"type": kind, "title": chart.title, "x": chart.x, "y": chart.y})
    return {"title": spec.title, "kpis": kpis, "charts": charts}
