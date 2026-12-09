import { Badge } from "@/components/ui/badge"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { formatIsoDate } from "@/api/rfiApi"
import {
  type PresentationOutcome,
  type PresentationRemark,
} from "@/api/releaseStageApi"
import {
  DECISION_STATE_LABELS,
  DECISION_STATE_TONE,
  DECISION_TYPE_LABELS,
  PRESENTATION_OUTCOME_LABELS,
  PRESENTATION_OUTCOME_TONE,
  SEVERITY_LABELS,
  SEVERITY_TONE,
  STATUS_TONE,
  dictionaryLabel,
} from "@/api/spineDictionary"

interface PresentationOutcomesPanelProps {
  presentations: PresentationOutcome[]
}

function RemarkRow({ remark }: { remark: PresentationRemark }) {
  const tone = SEVERITY_TONE[remark.severity] ?? "neutral"
  return (
    <li className="flex flex-wrap items-baseline gap-2 border-b py-1 last:border-0">
      <Badge className={STATUS_TONE[tone]}>
        {dictionaryLabel(SEVERITY_LABELS, remark.severity)}
      </Badge>
      <span className="text-sm">{remark.formulation}</span>
      <span className="text-xs text-muted-foreground">
        {remark.section_code ? `раздел ${remark.section_code}` : "раздел не указан"}
        {remark.due_date ? ` · срок ${formatIsoDate(remark.due_date)}` : ""}
      </span>
    </li>
  )
}

/** Исходы предъявлений К5: факты и связанные объекты, без редактирования. */
export function PresentationOutcomesPanel({
  presentations,
}: PresentationOutcomesPanelProps) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Исходы предъявлений</CardTitle>
        <CardDescription>
          Протоколы и замечания из СОД — только просмотр, факты не редактируются
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {presentations.length === 0 ? (
          <p className="py-4 text-center text-sm text-muted-foreground">
            Предъявлений пока нет — обновите К5 из СОД
          </p>
        ) : (
          presentations.map((presentation) => {
            return (
              <div key={presentation.id} className="space-y-2 rounded-lg border p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium">
                      Протокол {presentation.external_id}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      Комплект: {presentation.increment_external_id ?? "—"}
                      {presentation.presented_at
                        ? ` · предъявлен ${formatIsoDate(
                            presentation.presented_at.slice(0, 10),
                          )}`
                        : ""}
                    </p>
                  </div>
                  <Badge
                    className={
                      STATUS_TONE[
                        PRESENTATION_OUTCOME_TONE[presentation.outcome] ?? "neutral"
                      ]
                    }
                  >
                    {PRESENTATION_OUTCOME_LABELS[presentation.outcome] ??
                      presentation.outcome}
                  </Badge>
                </div>

                {presentation.remarks.length > 0 && (
                  <div>
                    <p className="text-xs font-medium text-muted-foreground">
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
                  <p className="text-xs text-muted-foreground">
                    Материализовано: задачи ({presentation.created_tasks})
                  </p>
                )}

                {presentation.decision && (
                  <div className="rounded-md bg-muted/50 p-2 text-sm">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs text-muted-foreground">
                        Решение по протоколу:
                      </span>
                      <Badge
                        className={
                          STATUS_TONE[
                            DECISION_STATE_TONE[presentation.decision.state] ??
                              "neutral"
                          ]
                        }
                      >
                        {DECISION_STATE_LABELS[presentation.decision.state] ??
                          presentation.decision.state}
                      </Badge>
                      {presentation.decision.decision_type && (
                        <span className="text-xs text-muted-foreground">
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
