import { GitCompareArrows } from "lucide-react"
import { type Change } from "@/api/revisionApi"
import { Card, CardHeader, CardContent, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCaption,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { EmptyState } from "@/components/EmptyState"
import { RegistrySkeleton } from "@/components/RegistrySkeleton"
import { ChangeRow } from "./ChangeRow"

interface RevisionDiffViewProps {
  changes: Change[]
  isLoading: boolean
  /** Передаётся только при праве записи: OBSERVER кнопок решения не видит. */
  onDecideChange?: (change: Change) => void
}

export function RevisionDiffView({
  changes,
  isLoading,
  onDecideChange,
}: RevisionDiffViewProps) {
  if (isLoading) {
    return <RegistrySkeleton rows={4} cols={5} />
  }

  if (changes.length === 0) {
    return (
      <EmptyState
        icon={<GitCompareArrows />}
        title="Изменений нет"
        hint="В этой ревизии не зафиксировано расхождений «было/стало»."
      />
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Изменения ревизии</CardTitle>
      </CardHeader>
      <CardContent>
        <Table>
          <TableCaption className="sr-only">
            Изменения ревизии: поле, было, стало, статус и решение
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead className="w-[200px]">Поле</TableHead>
              <TableHead className="w-[200px]">Было</TableHead>
              <TableHead className="w-[200px]">Стало</TableHead>
              <TableHead className="w-[150px]">Статус</TableHead>
              <TableHead className="w-[180px]">Решение</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {changes.map((change) => (
              <ChangeRow
                key={change.id}
                change={change}
                onDecide={onDecideChange}
              />
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}
