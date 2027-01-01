"""DTO CDE-tracker (change cde-tracker, этап 4)."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator

from backend.src.domain.services.cde_query_service import CATEGORIES


class CdeCategoryUpdateRequest(BaseModel):
    """Смена категории замечания с оптимистичной блокировкой."""

    category: str = Field(description="Одна из 4 категорий CDE-tracker")
    version: int = Field(
        ge=0, description="Текущая версия строки (category_version) для optimistic lock"
    )

    @field_validator("category")
    @classmethod
    def _validate_category(cls, value: str) -> str:
        v = (value or "").strip()
        if v not in CATEGORIES:
            raise ValueError(
                "Категория должна быть одной из: " + "; ".join(CATEGORIES)
            )
        return v


class CdePlanDueDatesUpdateRequest(BaseModel):
    """Правка сроков готовности комплектов плана выдачи (7.2)."""

    changes: dict[str, str | None] = Field(
        default_factory=dict,
        description="Словарь {шифр комплекта: ISO-дата готовности | null}",
    )
