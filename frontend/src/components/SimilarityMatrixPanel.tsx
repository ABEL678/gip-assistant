import { useSimilarityMatrix } from "@/hooks/useGoals"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { ErrorState } from "@/components/ErrorState"
import { Skeleton } from "@/components/ui/skeleton"
import { toApiError } from "@/lib/apiError"

interface SimilarityMatrixPanelProps {
  projectId: string
}

export function SimilarityMatrixPanel({ projectId }: SimilarityMatrixPanelProps) {
  const { data, isPending, isError, error, refetch } = useSimilarityMatrix(projectId)

  const apiErr = isError ? toApiError(error) : null
  const errorDetail = apiErr
    ? [
        apiErr.status ? `Код ${apiErr.status}` : null,
        apiErr.detail,
      ]
        .filter(Boolean)
        .join(": ")
    : undefined

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-heading">Матрица смежников</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {isPending ? (
          <div
            role="status"
            aria-busy="true"
            aria-label="Загрузка матрицы смежников"
            className="space-y-2"
          >
            <span className="sr-only">Загрузка данных…</span>
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        ) : isError ? (
          <ErrorState
            message="Не удалось загрузить матрицу смежников"
            detail={errorDetail}
            onRetry={() => {
              void refetch()
            }}
          />
        ) : !data?.links?.length ? (
          <p className="text-sm text-muted-foreground">
            Связей нет: в договоре не найдено нужных разделов.
          </p>
        ) : (
          <ul className="space-y-2">
            {data.links.map((link, index) => (
              <li
                key={`${link.from_section}-${link.to_section}-${index}`}
                className="space-y-1 rounded-lg border border-line bg-surface p-3"
              >
                <p className="text-sm font-medium">
                  {link.from_section} ↔ {link.to_section}
                </p>
                <p className="text-sm text-muted-foreground">
                  Что: {link.what || "нет данных"}
                </p>
                <p className="text-sm text-muted-foreground">
                  Риск: {link.risk || "нет данных"}
                </p>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
