import { CheckCircle2, XCircle } from 'lucide-react'

interface Props {
  open: boolean
  success: boolean
  message: string
  enregistres?: number
  ignores?: number
  erreurs?: number
  onClose: () => void
}

export default function PieceResultModal({
  open,
  success,
  message,
  enregistres = 0,
  ignores = 0,
  erreurs = 0,
  onClose,
}: Props) {
  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/40 p-4">
      <div className="w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
        <div className="flex items-start gap-3">
          <div
            className={`grid size-10 place-items-center rounded-xl ${
              success ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-700'
            }`}
          >
            {success ? <CheckCircle2 size={20} /> : <XCircle size={20} />}
          </div>
          <div>
            <h2 className="text-lg font-medium">{message}</h2>
            {success && (
              <div className="mt-2 space-y-1 text-sm text-muted">
                <div>
                  {enregistres} exploitant
                  {enregistres > 1 ? 's' : ''} mis à jour
                </div>
                <div>{ignores} ignoré(s)</div>
                {erreurs > 0 && (
                  <div className="text-red-700">{erreurs} erreur(s)</div>
                )}
              </div>
            )}
          </div>
        </div>
        <div className="mt-6 flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Fermer
          </button>
        </div>
      </div>
    </div>
  )
}