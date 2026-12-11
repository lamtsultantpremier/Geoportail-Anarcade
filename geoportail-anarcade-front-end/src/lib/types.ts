export interface PhotoMatch {
  nom_fichier: string
  code_expl: string
  id_expl: number
  nom: string
  prenom: string
  lien_photo_existant: boolean
  content_b64?: string
  mime?: string
}

export interface PhotoNonMatch {
  nom_fichier: string
  code_candidat: string | null
  raison: string
}

export interface PhotoAnalyseResult {
  token: string | null
  matches: PhotoMatch[]
  preview: PhotoMatch[]
  non_matches: PhotoNonMatch[]
  ignores: PhotoNonMatch[]
  total_matches: number
  detail?: string
}