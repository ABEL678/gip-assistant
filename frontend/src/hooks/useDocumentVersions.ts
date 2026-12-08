import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  type DocumentVersionUpload,
  documentVersionsApi,
} from "@/api/documentVersionsApi"

export function useDocumentVersions(documentId: string) {
  return useQuery({
    queryKey: ["document-versions", documentId],
    queryFn: () => documentVersionsApi.listByDocument(documentId),
    enabled: !!documentId,
  })
}

export function useCurrentDocumentVersion(documentId: string) {
  return useQuery({
    queryKey: ["document-version-current", documentId],
    queryFn: () => documentVersionsApi.getCurrent(documentId),
    enabled: !!documentId,
  })
}

export function useDocumentVersion(versionId: string) {
  return useQuery({
    queryKey: ["document-version", versionId],
    queryFn: () => documentVersionsApi.getById(versionId),
    enabled: !!versionId,
  })
}

export function useCreateDocumentVersion(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (payload: DocumentVersionUpload) =>
      documentVersionsApi.create(documentId, payload),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["document-versions", documentId] })
    },
  })
}

export function useSetCurrentDocumentVersion(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (versionId: string) =>
      documentVersionsApi.setCurrent(documentId, versionId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["document-versions", documentId] })
      queryClient.invalidateQueries({ queryKey: ["document-version-current", documentId] })
    },
  })
}

export function useDeleteDocumentVersion(documentId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (versionId: string) => documentVersionsApi.delete(versionId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["document-versions", documentId] })
    },
  })
}
