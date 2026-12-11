import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { apiGet } from '../../lib/api'
import { toApiParams, type Filters } from '../filters/useFilters'

export interface EnquetesData {
  resume: { enquetes: number; enqueteurs: number; parcelles_avec_enqueteur: number; hectares_total: number}
  recherche: boolean
  total_trouves: number
  par_mois: { mois: string; enquetes: number }[]
  enqueteurs: {
    id: number
    nom: string | null
    contact: string | null
    code: string | null
    parcelles: number
    exploitants: number
    hectares: number
  }[]
}

export function useEnquetes(filters: Filters, search: { enq_nom: string; enq_tel: string }) {
  const params = { ...toApiParams(filters), ...search }
  return useQuery({
    queryKey: ['donnees-enquetes', params],
    queryFn: ({ signal }) => apiGet<EnquetesData>('/donnees/enquetes/', params, signal),
    placeholderData: keepPreviousData,
    staleTime: 1000 * 60 * 5,
  })
}