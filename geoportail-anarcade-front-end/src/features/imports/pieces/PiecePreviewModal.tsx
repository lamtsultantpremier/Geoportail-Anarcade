import { useState } from 'react'
import { CheckCircle2, Loader2, X } from 'lucide-react'
import { apiSend } from '../../../lib/api'
import type { PieceAnalyseResult, PieceFichier, PieceGroupe } from './types'

interface Props {
  open: boolean
  data: PieceAnalyseResult
  onClose: () => void
  onSaved: (result: {
    enregistres: number
    ignores: number
    erreurs: number
    message: string
  }) => void
}

interface LightboxItem {
  src: string
  title: string
  subtitle: string
}

export default function PiecePreviewModal({ open, data, onClose, onSaved }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [lightbox, setLightbox] = useState<LightboxItem | null>(null)

  if (!open) return null

  const openPreview = (g: PieceGroupe, f: PieceFichier) => {
    if (!f.content_b64) return
    setLightbox({
      src: `data:${f.mime || 'image/jpeg'};base64,${f.content_b64}`,
      title: `${g.code_expl} · pièce #${f.order}`,
      subtitle: [
        [g.prenom, g.nom].filter(Boolean).join(' '),
        g.type_piece,
        g.numero_piece,
        f.nom_fichier,
      ]
        .filter(Boolean)
        .join(' · '),
    })
  }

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
      }>('POST', '/pieces/enregistrer/', {
        token: data.token,
        remplacer: false,
      })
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
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col rounded-2xl bg-white shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between border-b border-line px-6 py-4">
          <div>
            <h2 className="text-lg font-medium">Prévisualisation des pièces</h2>
            <p className="mt-0.5 text-sm text-muted">
              {data.total_exploitants} exploitant
              {data.total_exploitants > 1 ? 's' : ''} · {data.total_fichiers} fichier
              {data.total_fichiers > 1 ? 's' : ''}
              {data.non_matches.length > 0 &&
                ` · ${data.non_matches.length} non reconnu(s)`}
              <span className="ml-1 text-muted">· cliquez une vignette pour agrandir</span>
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

        {/* Corps */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-4">
          {data.groupes.map((g) => (
            <div key={g.id_expl} className="rounded-xl border border-line p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <div className="font-medium">{g.code_expl}</div>
                  <div className="text-sm text-muted">
                    {[g.prenom, g.nom].filter(Boolean).join(' ') || '—'}
                  </div>
                  {(g.type_piece || g.numero_piece) && (
                    <div className="mt-1 text-xs text-muted">
                      {[g.type_piece, g.numero_piece].filter(Boolean).join(' · ')}
                    </div>
                  )}
                </div>
                <div className="text-right text-xs text-muted">
                  <div>
                    {g.nb_fichiers_recus} fichier
                    {g.nb_fichiers_recus > 1 ? 's' : ''} reçu
                    {g.nb_fichiers_recus > 1 ? 's' : ''}
                  </div>
                  {g.nb_pieces_attendu != null && (
                    <div
                      className={
                        g.nb_pieces_attendu !== g.nb_fichiers_recus
                          ? 'text-amber-700'
                          : ''
                      }
                    >
                      Attendu (Excel) : {g.nb_pieces_attendu}
                    </div>
                  )}
                  {g.chemin_photo_existant && (
                    <div className="mt-1 text-amber-700">
                      Pièces déjà présentes (non écrasées)
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                {g.fichiers.map((f) => (
                  <button
                    key={f.order}
                    type="button"
                    onClick={() => openPreview(g, f)}
                    disabled={!f.content_b64}
                    className="w-24 rounded-lg text-left transition hover:opacity-90 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:cursor-default disabled:opacity-60"
                    title={f.content_b64 ? 'Cliquer pour agrandir' : 'Aperçu non disponible'}
                  >
                    {f.content_b64 ? (
                      <img
                        src={`data:${f.mime || 'image/jpeg'};base64,${f.content_b64}`}
                        alt={`${g.code_expl}-${f.order}`}
                        className="size-24 rounded-lg object-cover ring-1 ring-black/5"
                      />
                    ) : (
                      <div className="grid size-24 place-items-center rounded-lg bg-canvas text-[11px] text-muted">
                        #{f.order}
                      </div>
                    )}
                    <div
                      className="mt-1 truncate text-[10px] text-muted"
                      title={f.nom_fichier}
                    >
                      {f.nom_fichier}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ))}

          {data.non_matches.length > 0 && (
            <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-3">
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
            <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>
          )}
        </div>

        {/* Footer */}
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
            className="flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {busy ? (
              <Loader2 size={16} className="animate-spin" />
            ) : (
              <CheckCircle2 size={16} />
            )}
            Enregistrer
          </button>
        </div>
      </div>

      {/* Lightbox */}
      {lightbox && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-4"
          onClick={() => setLightbox(null)}
        >
          <div
            className="relative flex max-h-[90vh] w-full max-w-4xl flex-col"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-start justify-between gap-3 text-white">
              <div>
                <div className="font-medium">{lightbox.title}</div>
                {lightbox.subtitle && (
                  <div className="text-sm text-white/70">{lightbox.subtitle}</div>
                )}
              </div>
              <button
                type="button"
                onClick={() => setLightbox(null)}
                className="rounded-lg bg-white/10 p-1.5 hover:bg-white/20"
              >
                <X size={18} />
              </button>
            </div>
            <img
              src={lightbox.src}
              alt={lightbox.title}
              className="max-h-[80vh] w-full rounded-xl object-contain bg-black/40"
            />
          </div>
        </div>
      )}
    </div>
  )
}