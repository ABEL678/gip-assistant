import { useState } from "react"
import { Card, CardHeader, CardContent, CardFooter, CardTitle } from "@/components/ui/card"
import { Label } from "@/components/ui/label"
import { Input } from "@/components/ui/input"
import { Button } from "@/components/ui/button"

interface VersionFormPayload {
  version: string
  file: File
  format_archive: string | null
  change_number: number | null
}

interface VersionFormProps {
  onSubmit: (payload: VersionFormPayload) => void
  onCancel: () => void
  isPending: boolean
}

export function VersionForm({ onSubmit, onCancel, isPending }: VersionFormProps) {
  const [version, setVersion] = useState("")
  const [file, setFile] = useState<File | null>(null)
  const [formatArchive, setFormatArchive] = useState("")
  const [changeNumber, setChangeNumber] = useState("")

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()

    if (!version.trim() || !file) {
      return
    }

    // Ключ объекта, SHA-256 и размер считает сервер при загрузке.
    onSubmit({
      version: version.trim(),
      file,
      format_archive: formatArchive.trim() || null,
      change_number: changeNumber.trim() ? Number(changeNumber) : null,
    })
  }

  return (
    <form onSubmit={handleSubmit}>
      <Card>
        <CardHeader>
          <CardTitle>Новая версия</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {/* version */}
          <div>
            <Label>Версия *</Label>
            <Input
              value={version}
              onChange={(e) => setVersion(e.target.value)}
              placeholder="v1.0"
            />
          </div>

          {/* file */}
          <div>
            <Label>Файл документа *</Label>
            <Input
              type="file"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            {file && (
              <p className="mt-1 text-sm text-muted-foreground">{file.name}</p>
            )}
          </div>

          {/* format_archive */}
          <div>
            <Label>Архивный формат</Label>
            <Input
              value={formatArchive}
              onChange={(e) => setFormatArchive(e.target.value)}
              placeholder="zip"
            />
          </div>

          {/* change_number */}
          <div>
            <Label>Номер изменения</Label>
            <Input
              type="number"
              value={changeNumber}
              onChange={(e) => setChangeNumber(e.target.value)}
              placeholder=""
            />
          </div>
        </CardContent>
        <CardFooter className="gap-2">
          <Button type="submit" disabled={isPending || !file}>
            {isPending ? "Загрузка..." : "Загрузить версию"}
          </Button>
          <Button variant="outline" type="button" onClick={onCancel}>
            Отмена
          </Button>
        </CardFooter>
      </Card>
    </form>
  )
}
