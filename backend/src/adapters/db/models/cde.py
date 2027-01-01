"""Модели CDE-tracker (таблицы cde_*, change cde-tracker).

CDE-tracker — часть ГИП-Ассистента: те же PostgreSQL-БД, сессии SQLAlchemy,
Alembic и таблица `projects`. Все таблицы имеют `project_id` (FK на
projects.id, ON DELETE CASCADE) — данные замечаний, листов, комплектов
и плана принадлежат проекту ГИП-Ассистента.

Имена с префиксом `cde_`, чтобы не пересекаться с существующими таблицами
(documents — ГОСТ-документы ГИП-Ассистента и т.д.).

Таблицы:
  cde_sheets          — документы/листы РД (порт documents vitro-tracker)
  cde_kits            — комплекты (порт complexes)
  cde_comments        — замечания + категория (optimistic lock полем version)
  cde_history_status  — снимки статусов замечаний
  cde_history_summary — снимки сводки по комплектам
  cde_plan_kits       — ведомость комплектов (план выдачи)
  cde_plan_drawings   — ведомость чертежей (план выдачи)
  cde_plan_upload_log — журнал загрузок ведомостей плана
  cde_sync_log        — журнал синхронизаций
  cde_ui_exclusions   — правило исключения листов (суффикс ЗД)
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column

from backend.src.adapters.db.base import Base

_PROJECT_FK = "projects.id"


def _project_column() -> Mapped[UUID]:
    """project_id проекта ГИП-Ассистента (FK projects.id)."""
    return mapped_column(
        postgresql.UUID(as_uuid=True),
        ForeignKey(_PROJECT_FK, ondelete="CASCADE"),
        nullable=False,
    )


class CdeSheetModel(Base):
    """Лист/файл РД из источника (порт documents vitro-tracker)."""

    __tablename__ = "cde_sheets"
    __table_args__ = (
        Index("idx_cde_sheets_project", "project_id"),
        Index("idx_cde_sheets_project_complex", "project_id", "complex"),
        Index("idx_cde_sheets_discipline", "discipline"),
        Index("idx_cde_sheets_guid", "vitro_guid"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    project_id: Mapped[UUID] = _project_column()
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="vitrocad")
    leaf: Mapped[str] = mapped_column(Text, nullable=False, default="")
    discipline: Mapped[str | None] = mapped_column(Text, nullable=True)
    section: Mapped[str | None] = mapped_column(Text, nullable=True)
    complex: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision: Mapped[str | None] = mapped_column(Text, nullable=True)
    dir_ref: Mapped[str | None] = mapped_column(Text, nullable=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    status_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    sheet_number: Mapped[str | None] = mapped_column(Text, nullable=True)
    vitro_guid: Mapped[str | None] = mapped_column(String(100), nullable=True)
    vitro_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    send_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    workflow_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class CdeKitModel(Base):
    """Комплект РД (порт complexes vitro-tracker)."""

    __tablename__ = "cde_kits"

    project_id: Mapped[UUID] = mapped_column(
        postgresql.UUID(as_uuid=True),
        ForeignKey(_PROJECT_FK, ondelete="CASCADE"),
        primary_key=True,
    )
    code: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    discipline: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdeCommentModel(Base):
    """Замечание к РД (порт comments vitro-tracker)."""

    __tablename__ = "cde_comments"
    __table_args__ = (
        Index("idx_cde_comments_project", "project_id"),
        Index("idx_cde_comments_doc", "doc_id"),
        Index("idx_cde_comments_status", "status"),
        Index("idx_cde_comments_category", "category"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    project_id: Mapped[UUID] = _project_column()
    doc_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    author: Mapped[str | None] = mapped_column(Text, nullable=True)
    created: Mapped[str | None] = mapped_column(Text, nullable=True)
    fix_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_user: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    category_updated_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    vitro_group_num: Mapped[float | None] = mapped_column(Float, nullable=True)
    vitro_group_id: Mapped[str | None] = mapped_column(String(100), nullable=True)


class CdeHistoryStatusModel(Base):
    """Снимок статусов замечаний (порт history_status)."""

    __tablename__ = "cde_history_status"
    __table_args__ = (Index("idx_cde_history_status_complex", "project_id", "complex"),)

    project_id: Mapped[UUID] = mapped_column(
        postgresql.UUID(as_uuid=True),
        ForeignKey(_PROJECT_FK, ondelete="CASCADE"),
        primary_key=True,
    )
    snapshot_date: Mapped[str] = mapped_column(String(32), primary_key=True)
    comment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str | None] = mapped_column(Text, nullable=True)
    complex: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdeHistorySummaryModel(Base):
    """Снимок сводки по комплектам (порт history_summary)."""

    __tablename__ = "cde_history_summary"

    project_id: Mapped[UUID] = mapped_column(
        postgresql.UUID(as_uuid=True),
        ForeignKey(_PROJECT_FK, ondelete="CASCADE"),
        primary_key=True,
    )
    snapshot_date: Mapped[str] = mapped_column(String(32), primary_key=True)
    complex: Mapped[str] = mapped_column(String(200), primary_key=True)
    total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    closed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Задача 2.4: «Закрыто» и «Выполнено» считаются раздельно.
    completed: Mapped[int | None] = mapped_column(Integer, nullable=True)
    annulled: Mapped[int | None] = mapped_column(Integer, nullable=True)
    active: Mapped[int | None] = mapped_column(Integer, nullable=True)
    percent: Mapped[float | None] = mapped_column(Float, nullable=True)


class CdePlanKitModel(Base):
    """Комплект плана выдачи (порт plan_kits)."""

    __tablename__ = "cde_plan_kits"

    project_id: Mapped[UUID] = mapped_column(
        postgresql.UUID(as_uuid=True),
        ForeignKey(_PROJECT_FK, ondelete="CASCADE"),
        primary_key=True,
    )
    code: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    discipline: Mapped[str | None] = mapped_column(Text, nullable=True)
    section: Mapped[str | None] = mapped_column(Text, nullable=True)
    plan_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdePlanDrawingModel(Base):
    """Чертёж плана выдачи (порт plan_drawings)."""

    __tablename__ = "cde_plan_drawings"
    __table_args__ = (Index("idx_cde_plan_drawings_kit", "project_id", "kit_code"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[UUID] = _project_column()
    kit_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    sheet_no: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    discipline: Mapped[str | None] = mapped_column(Text, nullable=True)
    section: Mapped[str | None] = mapped_column(Text, nullable=True)
    qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    planned_date: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_file: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_at: Mapped[str | None] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdePlanUploadLogModel(Base):
    """Журнал загрузок ведомостей плана выдачи."""

    __tablename__ = "cde_plan_upload_log"
    __table_args__ = (Index("idx_cde_plan_upload_log_project", "project_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[UUID] = _project_column()
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    uploaded_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    kind: Mapped[str | None] = mapped_column(String(50), nullable=True)
    rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OK")
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdeSyncLogModel(Base):
    """Журнал синхронизаций CDE-tracker."""

    __tablename__ = "cde_sync_log"
    __table_args__ = (Index("idx_cde_sync_log_started", "project_id", "started_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[UUID] = _project_column()
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source: Mapped[str] = mapped_column(String(30), nullable=False, default="vitrocad")
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="incremental")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OK")
    created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    changed: Mapped[bool] = mapped_column(nullable=False, default=False)
    insecure_tls: Mapped[bool] = mapped_column(nullable=False, default=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class CdeUiExclusionModel(Base):
    """Правило исключения листов (порт ui_exclusions)."""

    __tablename__ = "cde_ui_exclusions"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "kind", "value", name="uq_cde_ui_exclusions_project"
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[UUID] = _project_column()
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    value: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


