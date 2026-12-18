import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { Label } from "@/components/ui/label"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"

interface HeaderRowSelectorProps {
  previewRows: unknown[][]
  selectedIndex: number
  onSelect: (index: number) => void
}

function isFilledCell(cell: unknown): boolean {
  return cell !== null && cell !== undefined && String(cell).trim() !== ""
}

export function HeaderRowSelector({
  previewRows,
  selectedIndex,
  onSelect,
}: HeaderRowSelectorProps) {
  const filledRows = previewRows
    .map((row, idx) => ({
      idx,
      row,
      cells: row.filter(isFilledCell),
    }))
    .filter((entry) => entry.cells.length > 0)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-heading">Выберите строку с заголовками</CardTitle>
        <p className="text-body text-muted-foreground">
          Мы предположили строку {selectedIndex + 1}. Если это не так — укажите
          вручную. Заголовки — это строка, где написаны названия колонок
          («Тип», «Элемент», «Дата выдачи» и т.д.)
        </p>
      </CardHeader>
      <CardContent>
        {filledRows.length === 0 ? (
          <p className="text-body text-muted-foreground">
            В предпросмотре нет непустых строк. Проверьте лист файла или выберите
            другой файл.
          </p>
        ) : (
          <RadioGroup
            value={String(selectedIndex)}
            onValueChange={(v) => onSelect(Number(v))}
            className="space-y-2"
            aria-label="Строка заголовков"
          >
            {filledRows.map(({ idx, cells }) => {
              const isSelected = idx === selectedIndex
              const nonEmpty = cells.length

              return (
                <div
                  key={idx}
                  className={`flex items-start gap-3 rounded-md border p-3 ${
                    isSelected ? "border-primary bg-secondary" : "border-line"
                  }`}
                >
                  <RadioGroupItem value={String(idx)} id={`header-row-${idx}`} />
                  <Label
                    htmlFor={`header-row-${idx}`}
                    className="flex-1 cursor-pointer"
                  >
                    <div className="mb-1 text-caption text-muted-foreground">
                      Строка {idx + 1} ({nonEmpty} заполненных ячеек)
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {cells.slice(0, 15).map((cell, i) => (
                        <span
                          key={i}
                          className="inline-block rounded bg-muted px-2 py-0.5 text-caption"
                        >
                          {String(cell).slice(0, 40)}
                        </span>
                      ))}
                      {nonEmpty > 15 && (
                        <span className="text-caption text-muted-foreground">
                          +{nonEmpty - 15} ещё
                        </span>
                      )}
                    </div>
                  </Label>
                </div>
              )
            })}
          </RadioGroup>
        )}
      </CardContent>
    </Card>
  )
}
