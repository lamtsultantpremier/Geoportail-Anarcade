import { useRef, useState } from 'react'
import { Loader2, Upload, X } from 'lucide-react'
import { apiUpload } from '../../../lib/api'
import type { PieceAnalyseResult } from './types'

interface Props {
  open: boolean
  onClose: () => void
  onAnalysed: (data: PieceAnalyseResult) => void
}

export default function PieceImportModal({ open, onClose, onAnalysed }: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fileName, setFileName] = useState<string | null>(null)

  if (!open) return null

  const onFile = async (file: File | null) => {
    if (!file) return
    setFileName(file.name)
    setError(null)
    setBusy(true)
    try {
      const fd = new FormData()
      fd.append('fichier', file)
      const data = await apiUpload<PieceAnalyseResult>('/pieces/analyser/', fd)

      if (!data.token || data.total_exploitants === 0) {
        setError(
          data.detail ||
            'Aucun exploitant correspondant en base pour les fichiers sélectionnés.',
        )
        return
      }
      onAnalysed(data)
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Analyse impossible.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-medium">Importer des pièces justificatives</h2>
            <p className="mt-1 text-sm text-muted">
              Une image ou un ZIP. Le nom de fichier doit permettre d’identifier le code
              exploitant (ex. <code className="text-xs">EXP-00125_1.jpg</code>).
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-lg p-1 text-muted hover:bg-canvas"
          >
            <X size={18} />
          </button>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept=".jpg,.jpeg,.png,.zip,image/jpeg,image/png,application/zip"
          className="hidden"
          onChange={(e) => void onFile(e.target.files?.[0] ?? null)}
        />

        <button
          type="button"
          disabled={busy}
          onClick={() => inputRef.current?.click()}
          className="mt-5 flex w-full flex-col items-center gap-2 rounded-xl border border-dashed border-line bg-canvas/50 px-4 py-10 hover:border-indigo-400 hover:bg-indigo-50/40 disabled:opacity-60"
        >
          {busy ? (
            <Loader2 className="animate-spin text-indigo-600" />
          ) : (
            <Upload className="text-indigo-600" size={28} />
          )}
          <span className="text-sm font-medium">
            {busy ? 'Analyse en cours…' : 'Choisir une image ou un ZIP'}
          </span>
          {fileName && !busy && (
            <span className="text-xs text-muted">{fileName}</span>
          )}
        </button>

        {error && (
          <p className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>
        )}

        <div className="mt-5 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-xl bg-canvas px-5 py-2.5 text-sm font-semibold hover:bg-line disabled:opacity-50"
          >
            Fermer
          </button>
        </div>
      </div>
    </div>
  )
}