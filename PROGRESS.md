# PROGRESS.md — отчёты подсессий

## Шаг 4.1 — «Завершение RFI-слоя: домен, сервисы, репозитории» (08.12.2026)

Ветка: `feat/rfi-pipeline-cleanup` (от `main` a3efe59). Push не делался.

### Сделано

1. **Серверная дедупликация предложений** — `backend/src/domain/services/rfi_proposal_service.py`:
   `create` не возвращается, если по той же причине (`rfi_cause_decision_id`) уже есть
   открытый RFI (`rfi_state` не в `closed`/`registered`; `None` = открытый);
   `escalate` не возвращается для уже эскалированного RFI. Без `processed_at`, без миграции.
2. **`RfiRead.description`** — `backend/src/application/dto/rfi.py`; отдаётся в `GET /rfis/{id}`
   и в списке RFI, у старых RFI `null`.
3. **Эскалация §11** — поведение не менялось (соответствует §7: только `rfi_state = escalated`);
   расхождение §7 vs §11 вынесено владельцу в `docs/context/TASKS.md` §4 и `API.md` §14.
4. **N+1 + развязка репозиториев** — новый `backend/src/adapters/db/repositories/task_mapping.py`
   (`to_domain`, `fetch_premise_ids`, `fetch_premise_ids_batch`); `task_repo.py` грузит premise_ids
   батчем (`IN`), `rfi_repository.py` больше не зависит от private-членов `SqlAlchemyTaskRepository`
   (композиция убрана, DI упрощён, списки тоже батчевые).
5. **B027** — `TaskRepository.get_by_pair` объявлен `@abstractmethod`
   (`backend/src/domain/ports/repositories.py`).
6. **Fixture** — `TestGoalPremiseIdsIntegration` без `session.begin()`/COMMIT, изоляция через
   `try/finally: rollback`.
7. **Docs** — `TASKS.md` (журнал, §4, метрики), `API.md` §14. `DATABASE.md` §2.17–2.19:
   дублей нет (проверено), правок не потребовалось.

### Верификация

- `pytest backend/tests/ -q` — **616 passed**, 0 skipped (baseline 604, +12 тестов).
- `ruff check backend/` — **184** (baseline 185; новых замечаний нет, −1 pre-existing).
- `app.openapi()` diff — единственное изменение: `description` в схеме `RfiRead`.
- Серверная дедупликация подтверждена на HTTP-уровне (`test_proposal_disappears_after_approval`,
  `test_escalation_proposal_disappears_after_escalation`) и сквозным тестом с БД
  (`test_rfi_proposal_dedup_end_to_end.py`).

### Открытый вопрос владельцу

`spec_week_4.md` §7 (эндпоинт эскалации: только `rfi_state = escalated`) vs §11 (демо:
«Action «Эскалировать» создан»). Варианты: (а) поправить §11; (б) создавать Action через
`ActionService` по шаблону (`formulation` = «Эскалировать RFI: {title}», `task_id` = RFI,
`state` = plan, `deadline` = `rfi_due_date`) и поправить §7.

Коммит: `ffdec2f fix(rfi): server-side proposal dedup, RfiRead.description, batch premise_ids, B027, fixture isolation`.
