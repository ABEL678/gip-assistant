import { useId } from "react"
import { type FieldDefinition } from "@/api/entityApi"
import { Card, CardHeader, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Trash2, ChevronUp, ChevronDown } from "lucide-react"

const FIELD_TYPES = [
  { value: "text", label: "Текст" },
  { value: "textarea", label: "Многострочный" },
  { value: "number", label: "Число" },
  { value: "date", label: "Дата" },
  { value: "select", label: "Выбор" },
  { value: "multiselect", label: "Множественный выбор" },
  { value: "boolean", label: "Чекбокс" },
  { value: "url", label: "Ссылка" },
  { value: "email", label: "Email" },
]

interface FieldEditorProps {
  field: FieldDefinition
  index: number
  onChange: (field: FieldDefinition) => void
  onDelete: () => void
  onMoveUp: () => void
  onMoveDown: () => void
  canMoveUp: boolean
  canMoveDown: boolean
  /** Только чтение: OBSERVER не редактирует поля типа (ТЗ §5.4, §8.6). */
  readOnly?: boolean
}

export function FieldEditor({
  field,
  index,
  onChange,
  onDelete,
  onMoveUp,
  onMoveDown,
  canMoveUp,
  canMoveDown,
  readOnly = false,
}: FieldEditorProps) {
  const baseId = useId()
  const keyId = `${baseId}-key`
  const labelId = `${baseId}-label`
  const descriptionId = `${baseId}-description`
  const typeId = `${baseId}-type`
  const requiredId = `${baseId}-required`
  const defaultId = `${baseId}-default`
  const optionsId = `${baseId}-options`
  const fieldName = field.label.trim() || field.key || `поле ${index + 1}`

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-subhead">
            {index + 1}. {field.key || "новое поле"}
          </span>
          {!readOnly ? (
            <div className="flex gap-1">
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                disabled={!canMoveUp}
                onClick={onMoveUp}
                aria-label={`Переместить поле «${fieldName}» выше`}
                title="Переместить выше"
              >
                <ChevronUp aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                disabled={!canMoveDown}
                onClick={onMoveDown}
                aria-label={`Переместить поле «${fieldName}» ниже`}
                title="Переместить ниже"
              >
                <ChevronDown aria-hidden="true" />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                onClick={onDelete}
                aria-label={`Удалить поле «${fieldName}»`}
                title="Удалить поле"
              >
                <Trash2 aria-hidden="true" className="text-status-attention" />
              </Button>
            </div>
          ) : null}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Key */}
        <div className="grid gap-2">
          <Label htmlFor={keyId}>Ключ поля (key)</Label>
          <Input
            id={keyId}
            value={field.key}
            disabled={readOnly}
            onChange={(e) => {
              const v = e.target.value
              if (/^[a-zA-Z0-9_]*$/.test(v)) {
                onChange({ ...field, key: v })
              }
            }}
            placeholder="field_name"
          />
        </div>

        {/* Label */}
        <div className="grid gap-2">
          <Label htmlFor={labelId}>Название поля</Label>
          <Input
            id={labelId}
            value={field.label}
            disabled={readOnly}
            onChange={(e) => onChange({ ...field, label: e.target.value })}
          />
        </div>

        {/* Description */}
        <div className="grid gap-2">
          <Label htmlFor={descriptionId}>Описание</Label>
          <Input
            id={descriptionId}
            value={field.description ?? ""}
            disabled={readOnly}
            onChange={(e) => onChange({ ...field, description: e.target.value })}
            placeholder="Описание поля"
          />
        </div>

        {/* Type */}
        <div className="grid gap-2">
          <Label htmlFor={typeId}>Тип</Label>
          <Select
            value={field.type}
            onValueChange={(v) => onChange({ ...field, type: v })}
            disabled={readOnly}
          >
            <SelectTrigger id={typeId}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {FIELD_TYPES.map((t) => (
                <SelectItem key={t.value} value={t.value}>
                  {t.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {/* Required */}
        <div className="flex items-center gap-2">
          <Checkbox
            id={requiredId}
            checked={field.required}
            disabled={readOnly}
            onCheckedChange={(v) =>
              onChange({ ...field, required: !!v })
            }
          />
          <Label htmlFor={requiredId}>Обязательное</Label>
        </div>

        {/* Default */}
        {["text", "number", "textarea", "url", "email"].includes(field.type) && (
          <div className="grid gap-2">
            <Label htmlFor={defaultId}>Значение по умолчанию</Label>
            <Input
              id={defaultId}
              value={field.default != null ? String(field.default) : ""}
              disabled={readOnly}
              onChange={(e) => {
                const v = e.target.value
                onChange({
                  ...field,
                  default: field.type === "number" ? (v === "" ? undefined : Number(v)) : v,
                })
              }}
              placeholder="Значение по умолчанию"
              type={field.type === "number" ? "number" : "text"}
            />
          </div>
        )}

        {/* Options */}
        {(field.type === "select" || field.type === "multiselect") && (
          <div className="grid gap-2">
            <Label htmlFor={optionsId}>Варианты (через запятую)</Label>
            <Input
              id={optionsId}
              value={field.options?.join(", ")}
              disabled={readOnly}
              onChange={(e) =>
                onChange({
                  ...field,
                  options: e.target.value
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                })
              }
              placeholder="Вариант 1, Вариант 2, ..."
            />
          </div>
        )}
      </CardContent>
    </Card>
  )
}
