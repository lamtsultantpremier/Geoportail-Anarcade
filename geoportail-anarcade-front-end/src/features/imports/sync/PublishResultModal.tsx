import { CheckCircle2, XCircle } from 'lucide-react'
// import { type BilanSimple } from '../DataSentPage'

interface BilanSimple {
  crees?: number
  mis_a_jour?: number
  ignores?: number
  [key: string]: unknown
}

interface Props {
  open: boolean
  success: boolean
  message: string
  detail?: string
  bilans?: {
    referentiels?: {
      zones_denombrement?: BilanSimple
      localites?: BilanSimple
      niveaux_instruction?: BilanSimple
      modes_faire_valoir?: BilanSimple
      quartiers?: BilanSimple
    },
    menages?: BilanSimple
    exploitants?: BilanSimple
    parcelles?: BilanSimple
    parcelles_info?:BilanSimple
    denombrements?:BilanSimple
    pieces_justificatifs?:BilanSimple
    enquetes?:BilanSimple
    georeferencements?:BilanSimple
  }
  onClose: () => void
}

function ligne(label: string, b?: BilanSimple) {
  if (!b) return null
  const crees = b.crees ?? 0
  const maj = b.mis_a_jour ?? 0
  return (
    <div className="flex justify-between gap-4 text-[13px]">
      <span className="text-muted">{label}</span>
      <span className="font-medium">
        {crees} créé{crees > 1 ? 's' : ''}
        {maj > 0 ? ` · ${maj} maj` : ''}
      </span>
    </div>
  )
}

export default function PublishResultModal({
  open,
  success,
  message,
  detail,
  bilans,
  onClose,
}: Props) {
  if (!open) return null
  const ref = bilans?.referentiels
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
            {detail && <p className="mt-1 text-sm text-muted">{detail}</p>}
          </div>
        </div>

        {success && bilans && (
          <div className="mt-4 max-h-[50vh] space-y-3 overflow-y-auto rounded-xl border border-line bg-canvas/50 p-3">
            {ref && (
              <div className="space-y-1">
                <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">
                  Référentiels
                </div>
                {ligne('Zones de dénombrement', ref.zones_denombrement)}
                {ligne('Localités', ref.localites)}
                {ligne('Niveaux d’instruction', ref.niveaux_instruction)}
                {ligne('Modes de faire-valoir', ref.modes_faire_valoir)}
                {ligne('Quartiers', ref.quartiers)}
              </div>
            )}

            <div className="space-y-1 border-t border-line pt-2">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-muted">
                Données métier
              </div>
              {ligne('Ménages', bilans.menages)}
              {ligne('Dénombrements', bilans.denombrements)}
              {ligne('Exploitants', bilans.exploitants)}
              {ligne('Pièces justificatives', bilans.pieces_justificatifs)}
              {ligne('Parcelles', bilans.parcelles)}
              {ligne('Géoréférencements', bilans.georeferencements)}
              {ligne('Infos parcelles', bilans.parcelles_info)}
              {ligne('Enquêtes', bilans.enquetes)}
            </div>
          </div>
        )}

        <div className="mt-6 flex justify-end">
          <button
            onClick={onClose}
            className="rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
          >
            Fermer
          </button>
        </div>
      </div>
    </div>
  )
}