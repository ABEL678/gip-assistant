import { Filter, X } from "lucide-react"
import type { CdeFilterOptions } from "@/api/cdeApi"
import {
  EMPTY_CDE_FILTERS,
  applyFilterChange,
  cdeFiltersToSearchParams,
  type CdeFilterState,
} from "@/lib/cdeFilters"
import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Input } from "@/components/ui/input"

/**
 * CDE-tracker: единый каскадный фильтр-бар (порт `_filters.py` vitro-tracker).
 *
 * Ряд 1 — каскад Дисциплина → Раздел → Расположение → Комплект → Марка.
 * Ряд 2 — статус замечания, группа статуса листа, категория, поиск.
 * Справочники приходят с сервера (`GET /api/cde/projects/{id}/filters`).
 * Смена верхнего уровня сбрасывает зависимые нижние (см. `applyFilterChange`).
 */

const ALL = "__all__"

export interface CdeFilterBarProps {
  options: CdeFilterOptions | undefined
  value: CdeFilterState
  onChange: (next: CdeFilterState) => void
  showCategory?: boolean
}

export { cdeFiltersToSearchParams }

function asSelectValue(v: string): string {
  return v || ALL
}

function fromSelectValue(v: string): string {
  return v === ALL ? "" : v
}

function FilterSelect({
  label,
  placeholder,
  value,
  items,
  disabled,
  onValueChange,
}: {
  label: string
  placeholder?: string
  value: string
  items: { value: string; label: string }[]
  disabled?: boolean
  onValueChange: (value: string) => void
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-caption text-muted-foreground">{label}</span>
      <Select
        value={asSelectValue(value)}
        onValueChange={(v) => onValueChange(fromSelectValue(v))}
        disabled={disabled}
      >
        <SelectTrigger className="min-w-[160px]" aria-label={label}>
          <SelectValue placeholder={placeholder ?? "Все"} />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>Все</SelectItem>
          {items.map((item) => (
            <SelectItem key={item.value} value={item.value}>
              {item.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}

export function CdeFilterBar({
  options,
  value,
  onChange,
  showCategory = true,
}: CdeFilterBarProps) {
  const disciplines = options?.disciplines ?? []
  const sections = options?.sections ?? []
  const locations = options?.locations ?? []
  const complexes = options?.complexes ?? []
  const marks = options?.marks ?? []
  const remarkStatuses = options?.remark_statuses ?? []
  const sheetGroups = options?.sheet_groups ?? []
  const categories = options?.categories ?? []

  const set = (key: keyof CdeFilterState) => (v: string) =>
    onChange(applyFilterChange(value, key, v))

  const hasActive = Object.values(value).some((x) => !!x)

  return (
    <div
      data-testid="cde-filter-bar"
      className="flex flex-col gap-2 rounded-lg border border-line bg-card p-3"
    >
      <div className="flex flex-wrap items-end gap-2">
        <Filter aria-hidden="true" className="size-4 text-muted-foreground" />
        <FilterSelect
          label="Дисциплина"
          value={value.discipline}
          items={disciplines.map((d) => ({ value: d.code, label: d.label }))}
          onValueChange={set("discipline")}
        />
        <FilterSelect
          label="Раздел"
          value={value.section}
          items={sections.map((s) => ({ value: s, label: s }))}
          disabled={!options}
          onValueChange={set("section")}
        />
        <FilterSelect
          label="Расположение"
          value={value.location}
          items={locations.map((s) => ({ value: s, label: s }))}
          disabled={!options}
          onValueChange={set("location")}
        />
        <FilterSelect
          label="Комплект"
          value={value.complex}
          items={complexes.map((s) => ({ value: s, label: s }))}
          disabled={!options}
          onValueChange={set("complex")}
        />
        <FilterSelect
          label="Марка"
          value={value.marka}
          items={marks.map((s) => ({ value: s, label: s }))}
          disabled={!options}
          onValueChange={set("marka")}
        />
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <FilterSelect
          label="Статус замечания"
          value={value.status}
          items={remarkStatuses.map((s) => ({ value: s, label: s }))}
          onValueChange={set("status")}
        />
        <FilterSelect
          label="Статус листа"
          value={value.sheet_group}
          items={sheetGroups.map((s) => ({ value: s, label: s }))}
          onValueChange={set("sheet_group")}
        />
        {showCategory && (
          <FilterSelect
            label="Категория"
            value={value.category}
            items={categories.map((s) => ({ value: s, label: s }))}
            onValueChange={set("category")}
          />
        )}
        <div className="flex flex-col gap-1">
          <span className="text-caption text-muted-foreground">Поиск</span>
          <Input
            aria-label="Поиск по замечаниям"
            placeholder="Текст замечания, шифр, автор…"
            value={value.q}
            onChange={(e) => onChange({ ...value, q: e.target.value })}
            className="min-w-[220px]"
          />
        </div>
        {hasActive && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onChange({ ...EMPTY_CDE_FILTERS })}
          >
            <X aria-hidden="true" />
            Сбросить
          </Button>
        )}
      </div>
    </div>
  )
}
