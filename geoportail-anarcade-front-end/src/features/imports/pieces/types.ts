export interface PieceFichier {
  order: number
  nom_fichier: string
  tmp_name: string
  mime: string
  content_b64: string | null
}

export interface PieceGroupe {
  code_expl: string
  id_expl: number
  nom: string
  prenom: string
  type_piece: string | null
  numero_piece: string | null
  nb_pieces_attendu: number | null
  nb_fichiers_recus: number
  chemin_photo_existant: boolean
  fichiers: PieceFichier[]
}

export interface PieceNonMatch {
  nom_fichier: string
  code_candidat: string | null
  raison: string
}

export interface PieceAnalyseResult {
  token: string | null
  groupes: PieceGroupe[]
  non_matches: PieceNonMatch[]
  ignores: PieceNonMatch[]
  total_exploitants: number
  total_fichiers: number
  detail?: string
}