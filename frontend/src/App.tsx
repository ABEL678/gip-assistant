import { BrowserRouter, Routes, Route } from "react-router-dom"
import { AdminRoute } from "@/auth/AdminRoute"
import { ProtectedRoute } from "@/auth/ProtectedRoute"
import { Layout } from "@/components/Layout"
import { LoginPage } from "@/pages/LoginPage"
import { VerifyEmailPage } from "@/pages/VerifyEmailPage"
import { ProjectsPage } from "@/pages/ProjectsPage"
import { ProjectPage } from "@/pages/ProjectPage"
import { ImportExcelPage } from "@/pages/ImportExcelPage"
import { MatrixPage } from "@/pages/MatrixPage"
import { CrossTaskTasksPage } from "@/pages/CrossTaskTasksPage"
import { EntityTypesPage } from "@/pages/EntityTypesPage"
import { EntityTypeConstructorPage } from "@/pages/EntityTypeConstructorPage"
import { EntitiesPage } from "@/pages/EntitiesPage"
import { DocumentConstructorPage } from "@/pages/DocumentConstructorPage"
import { DocumentLinksPage } from "@/pages/DocumentLinksPage"
import { DocumentVersionsPage } from "@/pages/DocumentVersionsPage"
import { DocumentsPage } from "@/pages/DocumentsPage"
import { RevisionsPage } from "@/pages/RevisionsPage"
import { RevisionDiffPage } from "@/pages/RevisionDiffPage"
import { PremisesPage } from "@/pages/PremisesPage"
import { GoalsPage } from "@/pages/GoalsPage"
import { ResultsPage } from "@/pages/ResultsPage"
import { ActionsPage } from "@/pages/ActionsPage"
import { ProjectStandardsPage } from "@/pages/ProjectStandardsPage"
import { UploadSourcesPage } from "@/pages/UploadSourcesPage"
import { ProjectCanvasPage } from "@/pages/ProjectCanvasPage"
import { TimelineDemoPage } from "@/pages/TimelineDemoPage"
import { TimelinePage } from "@/pages/TimelinePage"
import { GoalGraph } from "@/pages/CanvasDemoPage"
import { SkeletonDemoPage } from "@/pages/SkeletonDemoPage"
import { DecisionsPage } from "@/pages/DecisionsPage"
import { ManagementDecisionsPage } from "@/pages/ManagementDecisionsPage"
import { NormsPage } from "@/pages/NormsPage"
import { DecisionLinkPage } from "@/pages/DecisionLinkPage"
import { RfiPage } from "@/pages/RfiPage"
import { AgentBuilderPage } from "@/pages/AgentBuilderPage"
import { AgentWorkspacePage } from "@/pages/AgentWorkspacePage"
import { AdminLLMPage } from "@/pages/AdminLLMPage"
import { ReleaseStagePage } from "@/pages/ReleaseStagePage"
import { DeadlineDashboardPage } from "@/pages/DeadlineDashboardPage"
import { CdeTrackerPage } from "@/pages/CdeTrackerPage"
import { NotFoundPage } from "@/pages/NotFoundPage"
import { ToastHost } from "@/components/ToastHost"
import { TooltipProvider } from "@/components/ui/tooltip"

// Шаг 7 Спеки: демо-маршруты (timeline-demo, canvas-demo, skeleton-demo) —
// только за флагом; без флага не регистрируются и уходят в catch-all 404.
// Включает только явное "true"; по умолчанию выключено.
const ENABLE_DEMO_ROUTES = import.meta.env.VITE_ENABLE_DEMO_ROUTES === "true"

function App() {
  return (
    <BrowserRouter>
      <TooltipProvider>
        <ToastHost>
          <Routes>
            {/* Вход/регистрация — вне Layout и вне защиты. */}
            <Route path="login" element={<LoginPage />} />
            {/* Подтверждение почты кодом из письма — публичный экран: код
                вводят до входа, письмо может прийти на любой адрес. */}
            <Route path="verify-email" element={<VerifyEmailPage />} />

            {/* Защищённые маршруты: ProtectedRoute → Layout. */}
            <Route element={<ProtectedRoute />}>
              <Route element={<Layout />}>
                <Route index element={<ProjectsPage />} />

                {/* Админские маршруты: только is_admin. */}
                <Route element={<AdminRoute />}>
                  <Route path="admin/llm" element={<AdminLLMPage />} />
                </Route>

                <Route path="projects/:id" element={<ProjectPage />} />
                <Route path="projects/:id/import" element={<ImportExcelPage />} />
                <Route path="projects/:id/matrix" element={<MatrixPage />} />
                <Route path="projects/:id/matrix/:crossTaskId" element={<CrossTaskTasksPage />} />
                <Route path="projects/:id/entity-types" element={<EntityTypesPage />} />
                <Route path="projects/:id/entity-types/new" element={<EntityTypeConstructorPage />} />
                <Route path="projects/:id/entity-types/:entityTypeId/edit" element={<EntityTypeConstructorPage />} />
                <Route path="projects/:id/entity-types/:entityTypeId" element={<EntitiesPage />} />
                <Route path="projects/:id/documents" element={<DocumentsPage />} />
                <Route path="projects/:id/documents/new" element={<DocumentConstructorPage />} />
                <Route path="projects/:id/documents/:docId/edit" element={<DocumentConstructorPage />} />
                <Route path="projects/:id/documents/:docId/versions" element={<DocumentVersionsPage />} />
                <Route path="projects/:id/documents/:docId/links" element={<DocumentLinksPage />} />
                <Route path="projects/:id/documents/:docId/revisions" element={<RevisionsPage />} />
                <Route path="projects/:id/documents/:docId/revisions/:revisionId" element={<RevisionDiffPage />} />
                <Route path="projects/:id/premises" element={<PremisesPage />} />
                <Route path="projects/:id/results" element={<ResultsPage />} />
                <Route path="projects/:id/actions" element={<ActionsPage />} />
                <Route path="projects/:id/standards" element={<ProjectStandardsPage />} />
                <Route path="projects/:id/upload" element={<UploadSourcesPage />} />
                <Route path="projects/:id/canvas" element={<ProjectCanvasPage />} />
                <Route path="projects/:id/timeline" element={<TimelinePage />} />
                {ENABLE_DEMO_ROUTES && (
                  <>
                    <Route path="projects/:id/timeline-demo" element={<TimelineDemoPage />} />
                    <Route path="projects/:id/canvas-demo" element={<GoalGraph />} />
                    <Route path="projects/:id/skeleton-demo" element={<SkeletonDemoPage />} />
                  </>
                )}
                <Route path="projects/:id/goals" element={<GoalsPage />} />
                <Route path="projects/:id/decisions" element={<DecisionsPage />} />
                <Route path="projects/:id/management-decisions" element={<ManagementDecisionsPage />} />
                <Route path="projects/:id/stages/:stageId" element={<ReleaseStagePage />} />
                <Route path="projects/:id/deadlines" element={<DeadlineDashboardPage />} />
            <Route path="projects/:id/cde" element={<CdeTrackerPage />} />
                <Route path="projects/:id/rfis" element={<RfiPage />} />
                {/* Конструктор ИИ-агентов СОД (К7): вкладка «Агенты» (5.5). */}
                <Route path="projects/:projectId/agents" element={<AgentBuilderPage />} />
                {/* Рабочее место «Агенты» (волна 2.5): запуски, история, трасса, HITL. */}
                <Route path="projects/:projectId/agents/runs" element={<AgentWorkspacePage />} />
                <Route path="projects/:id/norms" element={<NormsPage />} />
                <Route path="projects/:id/decision-links" element={<DecisionLinkPage />} />

                {/* Неизвестный маршрут под авторизацией — 404, не редирект. */}
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Route>
          </Routes>
        </ToastHost>
      </TooltipProvider>
    </BrowserRouter>
  )
}

export default App
