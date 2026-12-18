import type { ReactNode } from "react"
import {
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  Clock,
  LoaderCircle,
  TriangleAlert,
} from "lucide-react"
import { StatusBadge } from "@/components/StatusBadge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { formatIsoDate } from "@/api/rfiApi"
import {
  type DecisionState,
  type DocumentStatusCode,
  type PresentationOutcomeStatus,
  type PresentationDocumentStatus,
  type PresentationOutcome,
  type PresentationRemark,
  type PresentationSetState,
  type PresentationSetStatus,
  type PullCompleteness,
  type PullDataState,
} from "@/api/releaseStageApi"
import {
  DECISION_STATE_LABELS,
  DECISION_TYPE_LABELS,
  DOCUMENT_STATUS_LABELS,
  PRESENTATION_OUTCOME_LABELS,
  SEVERITY_LABELS,
  SET_STATE_LABELS,
  dictionaryLabel,
} from "@/api/spineDictionary"
import {
  DOCUMENT_STATUS_TONE,
  PRESENTATION_OUTCOME_TONE,
  PRESENTATION_SET_STATE_TONE,
  SEVERITY_TONE,
  SPINE_DECISION_STATE_TONE,
} from "@/lib/statusTones"

/** Иконки статусов: «иконка + текст» (ТЗ §8.1.2, Спека §4.5). */
const SET_STATE_ICONS: Record<PresentationSetState, ReactNode> = {
  A: <CircleCheck />,
  B: <TriangleAlert />,
  C: <CircleX />,
  under_review: <LoaderCircle />,
  annulled: <CircleSlash />,
}

const DOCUMENT_STATUS_ICONS: Record<DocumentStatusCode, ReactNode> = {
  A: <CircleCheck />,
  B: <TriangleAlert />,
  C: <CircleX />,
}

const OUTCOME_ICONS: Record<PresentationOutcomeStatus, ReactNode> = {
  accepted: <CircleCheck />,
  accepted_with_remarks: <TriangleAlert />,
  rejected: <CircleX />,
}

const SEVERITY_ICONS: Record<string, ReactNode> = {
  blocking: <CircleX />,
  major: <TriangleAlert />,
  minor: <CircleDashed />,
}

const DECISION_ICONS: Record<DecisionState, ReactNode> = {
  plan: <Clock />,
  in_progress: <LoaderCircle />,
  proposed: <Clock />,
  accepted: <CircleCheck />,
  cancelled: <CircleX />,
  replaced: <CircleSlash />,
}

interface PresentationOutcomesPanelProps {
  presentations: PresentationOutcome[]
  /** Состояние полноты последнего снимка К5 (`null` — снимка ещё не было). */
  dataState?: PullDataState | null
  /** Что СОД сказал о своих данных К5: причина, оговорки, основание. */
  completeness?: PullCompleteness | null
}

/**
 * Причина пустой панели.
 *
 * Пустой список предъявлений сам по себе не отличим от «СОД ничего не отдал»,
 * поэтому причина берётся из снимка К5: `not_implemented` — контракт не
 * реализован на стороне СОД, `empty` — данных нет, `partial` — данные
 * неполные. Молчаливая пустота запрещена (аудит 2026-12-15).
 */
function emptyPanelNotice(
  state: PullDataState | null | undefined,
  completeness: PullCompleteness | null | undefined,
): { title: string; reason: string | null } {
  if (state === "not_implemented") {
    return {
      title: "СОД сообщает, что К5 ещё не реализован",
      reason:
        completeness?.reason ??
        "Предъявлений нет, потому что источник их пока не отдаёт.",
    }
  }
  if (state === "empty") {
    return {
      title: "Данных о предъявлениях пока нет",
      reason:
        completeness?.reason ??
        "СОД вернул конверт К5 без предъявлений — это отсутствие данных, а не факт «предъявлений не было».",
    }
  }
  if (!state) {
    return {
      title: "Снимок К5 ещё не получен",
      reason:
        "Запросите К5 у СОД кнопкой «Обновить из СОД» — до этого показывать нечего.",
    }
  }
  return {
    title: "Предъявлений пока нет",
    reason:
      completeness?.reason ??
      "СОД отдал пустой перечень предъявлений для этого этапа.",
  }
}

/** Оговорки СОД, которые обязаны быть видны рядом с фактом. */
function CompletenessNotes({
  state,
  completeness,
  hasRows,
}: {
  state?: PullDataState | null
  completeness?: PullCompleteness | null
  /** Есть ли строки в панели: при пустом списке причину даёт `emptyPanelNotice`. */
  hasRows: boolean
}) {
  if (!completeness) return null
  const notes: string[] = []
  if (completeness.not_implemented) {
    notes.push("СОД помечает К5 как реализованный частично (not_implemented).")
  }
  if (state === "partial" && completeness.missing.length > 0) {
    notes.push(`Нет групп данных: ${completeness.missing.join(", ")}.`)
  }
  // Снимок неполный, а строки есть: это остатки прошлых pull, и панель обязана
  // сказать, что свежий ответ пуст/неполон, — иначе расхождение «пустой снимок
  // + непустой список» читается как свежие данные (аудит 2026-12-15, I3).
  if (hasRows && state && state !== "complete" && completeness.reason) {
    notes.push(completeness.reason)
  }
  if (completeness.approximation) {
    notes.push(`Оговорка СОД: ${completeness.approximation}`)
  }
  if (completeness.basis) {
    notes.push(`Основание данных: ${completeness.basis}`)
  }
  if (notes.length === 0) return null
  return (
    <div className="rounded-md border border-dashed bg-muted/40 p-2 text-caption text-muted-foreground">
      {notes.map((note) => (
        <p key={note} className="mt-1 first:mt-0">
          {note}
        </p>
      ))}
    </div>
  )
}

/** Статус комплекта/тома: пришёл из СОД готовым, приёмник его не пересчитывает. */
function SetStatusBadge({ setStatus }: { setStatus: PresentationSetStatus }) {
  const scopeLabel =
    setStatus.scope === "том"
      ? "Том"
      : setStatus.scope === "комплект"
        ? "Комплект"
        : "Комплект/том"
  const state = setStatus.state
  const label = state
    ? SET_STATE_LABELS[state]
    : `состояние не распознано: ${setStatus.raw_state || "—"}`
  const tone = state ? PRESENTATION_SET_STATE_TONE[state] : "wait"
  return (
    <div className="flex flex-wrap items-baseline gap-2">
      <span className="text-caption text-muted-foreground">{scopeLabel}:</span>
      <StatusBadge
        tone={tone}
        icon={state ? SET_STATE_ICONS[state] : <CircleDashed />}
        label={label}
      />
      <span className="text-caption text-muted-foreground">
        статус комплекта — по наихудшему документу, расчёт СОД
      </span>
    </div>
  )
}

/** Статус документа А/В/С; нераспознанное значение показывается как есть. */
function DocumentStatusRow({ doc }: { doc: PresentationDocumentStatus }) {
  const label = doc.status
    ? DOCUMENT_STATUS_LABELS[doc.status]
    : `статус не распознан: ${doc.raw_status || "—"}`
  const tone = doc.status ? DOCUMENT_STATUS_TONE[doc.status] : "wait"
  return (
    <li className="flex flex-wrap items-baseline gap-2">
      <StatusBadge
        tone={tone}
        icon={doc.status ? DOCUMENT_STATUS_ICONS[doc.status] : <CircleDashed />}
        label={label}
      />
      <span className="text-body">
        {doc.title ?? doc.external_id ?? "документ без идентификатора"}
      </span>
      {doc.title && doc.external_id ? (
        <span className="text-caption text-muted-foreground">{doc.external_id}</span>
      ) : null}
    </li>
  )
}

/**
 * Блок статусов предъявления: документы А/В/С и состояние комплекта/тома.
 *
 * Пустой блок — не «всё хорошо»: если СОД статусов не прислал, панель говорит
 * об этом прямо, а не показывает согласование.
 */
function PresentationStatusesBlock({
  documentStatuses,
  setStatus,
}: {
  documentStatuses: PresentationDocumentStatus[]
  setStatus: PresentationSetStatus | null
}) {
  if (documentStatuses.length === 0 && setStatus === null) {
    return (
      <p className="text-caption text-muted-foreground">
        Статусы А/В/С СОД по этому протоколу не передал — показано то, что
        есть: исход и замечания.
      </p>
    )
  }
  return (
    <div className="space-y-2 rounded-md border border-dashed bg-muted/40 p-2">
      {setStatus !== null && <SetStatusBadge setStatus={setStatus} />}
      {documentStatuses.length > 0 && (
        <ul className="space-y-1">
          {documentStatuses.map((doc, index) => (
            <DocumentStatusRow
              key={`${doc.field ?? "doc"}-${doc.external_id ?? index}`}
              doc={doc}
            />
          ))}
        </ul>
      )}
    </div>
  )
}

function RemarkRow({ remark }: { remark: PresentationRemark }) {
  const tone = SEVERITY_TONE[remark.severity] ?? "wait"
  return (
    <li className="flex flex-wrap items-baseline gap-2 border-b py-1 last:border-0">
      <StatusBadge
        tone={tone}
        icon={SEVERITY_ICONS[remark.severity] ?? <CircleDashed />}
        label={dictionaryLabel(SEVERITY_LABELS, remark.severity)}
      />
      <span className="text-body">{remark.formulation}</span>
      <span className="text-caption text-muted-foreground">
        {remark.section_code ? `раздел ${remark.section_code}` : "раздел не указан"}
        {remark.due_date ? ` · срок ${formatIsoDate(remark.due_date)}` : ""}
      </span>
    </li>
  )
}

/** Исходы предъявлений К5: факты и связанные объекты, без редактирования. */
export function PresentationOutcomesPanel({
  presentations,
  dataState = null,
  completeness = null,
}: PresentationOutcomesPanelProps) {
  const emptyNotice = emptyPanelNotice(dataState, completeness)
  return (
    <Card>
      <CardHeader>
        <CardTitle>Исходы предъявлений</CardTitle>
        <CardDescription>
          Протоколы и замечания из СОД — только просмотр, факты не редактируются
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <CompletenessNotes
          state={dataState}
          completeness={completeness}
          hasRows={presentations.length > 0}
        />
        {presentations.length === 0 ? (
          <div className="py-4 text-center text-body">
            <p className="font-medium">{emptyNotice.title}</p>
            {emptyNotice.reason ? (
              <p className="mt-1 text-muted-foreground">{emptyNotice.reason}</p>
            ) : null}
          </div>
        ) : (
          presentations.map((presentation) => {
            return (
              <div key={presentation.id} className="space-y-2 rounded-lg border p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      Протокол {presentation.external_id}
                    </p>
                    <p className="text-caption text-muted-foreground">
                      Комплект: {presentation.increment_external_id ?? "—"}
                      {presentation.presented_at
                        ? ` · предъявлен ${formatIsoDate(
                            presentation.presented_at.slice(0, 10),
                          )}`
                        : ""}
                    </p>
                  </div>
                  <StatusBadge
                    tone={PRESENTATION_OUTCOME_TONE[presentation.outcome] ?? "wait"}
                    icon={
                      OUTCOME_ICONS[presentation.outcome] ?? <CircleDashed />
                    }
                    label={
                      PRESENTATION_OUTCOME_LABELS[presentation.outcome] ??
                      presentation.outcome
                    }
                  />
                </div>

                <PresentationStatusesBlock
                  documentStatuses={presentation.document_statuses ?? []}
                  setStatus={presentation.set_status ?? null}
                />

                {presentation.remarks.length > 0 && (
                  <div>
                    <p className="text-caption font-medium text-muted-foreground">
                      Замечания ({presentation.remarks.length})
                    </p>
                    <ul className="mt-1">
                      {presentation.remarks.map((remark) => (
                        <RemarkRow
                          key={`${presentation.id}-${remark.external_id}`}
                          remark={remark}
                        />
                      ))}
                    </ul>
                  </div>
                )}

                {(presentation.created_tasks ?? 0) > 0 && (
                  <p className="text-caption text-muted-foreground">
                    Материализовано: задачи ({presentation.created_tasks})
                  </p>
                )}

                {presentation.decision && (
                  <div className="rounded-md bg-muted/50 p-2 text-body">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-caption text-muted-foreground">
                        Решение по протоколу:
                      </span>
                      <StatusBadge
                        tone={
                          SPINE_DECISION_STATE_TONE[
                            presentation.decision.state
                          ] ??
                          "wait"
                        }
                        icon={
                          DECISION_ICONS[presentation.decision.state] ?? (
                            <Clock />
                          )
                        }
                        label={
                          DECISION_STATE_LABELS[presentation.decision.state] ??
                          presentation.decision.state
                        }
                      />
                      {presentation.decision.decision_type && (
                        <span className="text-caption text-muted-foreground">
                          {DECISION_TYPE_LABELS[presentation.decision.decision_type] ??
                            presentation.decision.decision_type}
                        </span>
                      )}
                    </div>
                    <p className="mt-1">{presentation.decision.formulation}</p>
                  </div>
                )}
              </div>
            )
          })
        )}
      </CardContent>
    </Card>
  )
}
