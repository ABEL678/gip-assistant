import { apiClient } from "./client"

// ====== Типы ======

export interface DocumentVersion {
  id: string
  document_id: string
  version: string
  change_number: number | null
  s3_key: string
  file_name: string
  hash_sha256: string
  format_original: string
  format_archive: string | null
  size_bytes: number
  is_current: boolean
  uploaded_by: string | null
  uploaded_at: string
}

export interface DocumentVersionUpload {
  version: string
  file: File
  format_archive?: string | null
  change_number?: number | null
}

// ====== API-клиент ======

export const documentVersionsApi = {
  // ---------- DocumentVersion ----------

  async listByDocument(documentId: string): Promise<DocumentVersion[]> {
    const { data } = await apiClient.get<DocumentVersion[]>(
      `/documents/${documentId}/versions`,
    )
    return data
  },

  async getCurrent(documentId: string): Promise<DocumentVersion> {
    const { data } = await apiClient.get<DocumentVersion>(
      `/documents/${documentId}/versions/current`,
    )
    return data
  },

  async getById(versionId: string): Promise<DocumentVersion> {
    const { data } = await apiClient.get<DocumentVersion>(
      `/document-versions/${versionId}`,
    )
    return data
  },

  // Загрузка — multipart: байты файла не идут в JSON, ключ и хэш считает сервер.
  async create(
    documentId: string,
    payload: DocumentVersionUpload,
  ): Promise<DocumentVersion> {
    const form = new FormData()
    form.append("version", payload.version)
    form.append("file", payload.file)
    if (payload.format_archive) {
      form.append("format_archive", payload.format_archive)
    }
    if (payload.change_number !== null && payload.change_number !== undefined) {
      form.append("change_number", String(payload.change_number))
    }

    const { data } = await apiClient.post<DocumentVersion>(
      `/documents/${documentId}/versions`,
      form,
    )
    return data
  },

  async download(versionId: string): Promise<Blob> {
    const { data } = await apiClient.get<Blob>(
      `/document-versions/${versionId}/download`,
      { responseType: "blob" },
    )
    return data
  },

  async setCurrent(
    documentId: string,
    versionId: string,
  ): Promise<void> {
    await apiClient.patch(`/documents/${documentId}/versions/${versionId}/set-current`)
  },

  async delete(versionId: string): Promise<void> {
    await apiClient.delete(`/document-versions/${versionId}`)
  },
}
