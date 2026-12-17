import { Link } from "react-router-dom"
import { Button } from "@/components/ui/button"

/** 404 для неизвестного маршрута (Спека §5.7, ТЗ §5.4). */
export function NotFoundPage() {
  return (
    <section
      aria-labelledby="not-found-title"
      className="mx-auto flex max-w-md flex-col items-center gap-4 py-16 text-center"
    >
      <p className="text-caption uppercase tracking-wide text-muted-foreground">
        404
      </p>
      <h1 id="not-found-title" className="text-display text-foreground">
        Страница не найдена
      </h1>
      <p className="text-body text-muted-foreground">
        Проверьте адрес или вернитесь к списку проектов — возможно, страница
        была перемещена.
      </p>
      <Button asChild>
        <Link to="/">На главную</Link>
      </Button>
    </section>
  )
}
