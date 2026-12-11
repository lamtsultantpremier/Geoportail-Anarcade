import { useState } from 'react'
import { CheckCircle2, Loader2, X } from 'lucide-react'
import { apiSend } from '../../../lib/api'
import type { PhotoAnalyseResult } from '../../../lib/types'

interface Props {
  open: boolean
  data: PhotoAnalyseResult
  onClose: () => void
  onSaved: (result: {
    enregistres: number
    ignores: number
    erreurs: number
    message: string
  }) => void
}

export default function PhotoPreviewModal({ open, data, onClose, onSaved }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!open) return null

  const save = async () => {
    if (!data.token) return
    setBusy(true)
    setError(null)
    try {
      const res = await apiSend<{
        ok: boolean
        message: string
        enregistres: number
        ignores: number
        erreurs: number
      }>('POST', '/photos/enregistrer/', { token: data.token, remplacer: false })
      onSaved({
        enregistres: res.enregistres,
        ignores: res.ignores,
        erreurs: res.erreurs,
        message: res.message,
      })
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Enregistrement impossible.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
      <div className="flex max-h-[90vh] w-full max-w-2xl flex-col rounded-2xl bg-white shadow-2xl">
        <div className="flex items-start justify-between border-b border-line px-6 py-4">
          <div>
            <h2 className="text-lg font-medium">Prévisualisation des photos</h2>
            <p className="mt-0.5 text-sm text-muted">
              {data.total_matches} correspondance
              {data.total_matches > 1 ? 's' : ''} trouvée
              {data.total_matches > 1 ? 's' : ''}
              {data.non_matches.length > 0 &&
                ` · ${data.non_matches.length} non reconnue(s)`}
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

        <div className="flex-1 overflow-y-auto px-6 py-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {data.preview.map((p) => (
              <div
                key={p.id_expl + p.nom_fichier}
                className="flex gap-3 rounded-xl border border-line p-3"
              >
                {p.content_b64 ? (
                  <img
                    src={`data:${p.mime || 'image/jpeg'};base64,${p.content_b64}`}
                    alt={p.code_expl}
                    className="size-20 shrink-0 rounded-lg object-cover"
                  />
                ) : (
                  <div className="grid size-20 place-items-center rounded-lg bg-canvas text-xs text-muted">
                    N/A
                  </div>
                )}
                <div className="min-w-0">
                  <div className="font-medium">{p.code_expl}</div>
                  <div className="text-sm text-muted">
                    {[p.prenom, p.nom].filter(Boolean).join(' ') || '—'}
                  </div>
                  <div className="truncate text-xs text-muted">{p.nom_fichier}</div>
                  {p.lien_photo_existant && (
                    <div className="mt-1 text-xs text-amber-700">
                      Photo déjà présente (non écrasée)
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>

          {data.total_matches > data.preview.length && (
            <p className="mt-3 text-xs text-muted">
              Aperçu des {data.preview.length} premières sur {data.total_matches}.
            </p>
          )}

          {data.non_matches.length > 0 && (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50/50 p-3">
              <div className="text-xs font-semibold uppercase tracking-wide text-amber-800">
                Non reconnus (ignorés à l’enregistrement)
              </div>
              <ul className="mt-2 max-h-28 space-y-1 overflow-y-auto text-xs text-amber-900">
                {data.non_matches.map((n) => (
                  <li key={n.nom_fichier}>
                    {n.nom_fichier}
                    {n.code_candidat ? ` → ${n.code_candidat}` : ''} — {n.raison}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {error && (
            <p className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>
          )}
        </div>

        <div className="flex justify-end gap-3 border-t border-line px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="rounded-xl bg-canvas px-5 py-2.5 text-sm font-semibold hover:bg-line disabled:opacity-50"
          >
            Annuler
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={busy || !data.token}
            className="flex items-center gap-2 rounded-xl bg-violet-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-violet-700 disabled:opacity-60"
          >
            {busy ? <Loader2 size={16} className="animate-spin" /> : <CheckCircle2 size={16} />}
            Enregistrer
          </button>
        </div>
      </div>
    </div>
  )
}