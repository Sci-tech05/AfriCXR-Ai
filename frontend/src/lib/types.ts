export type Role = "medecin" | "radiologue" | "personnel" | "admin" | "referent_ia" | "chercheur";

export type Statut =
  | "recu"
  | "qualite_insuffisante"
  | "en_analyse"
  | "non_concluant"
  | "a_valider"
  | "valide"
  | "modifie"
  | "rejete"
  | "annule";

export type Priorite = "urgent" | "prioritaire" | "standard" | "non_concluant" | "qualite_insuffisante";

export interface Utilisateur {
  id: number;
  identifiant: string;
  nom: string;
  fonction: string;
  roles: Role[];
  actif: boolean;
  signature: string;
  preferences: { lecture_aveugle?: boolean; langue?: string };
  totp_actif: boolean;
  doit_changer_mdp: boolean;
  verrouille: boolean;
}

export interface Session {
  jeton: string | null;
  expire_minutes: number;
  utilisateur: Utilisateur;
  etablissement: { id: number; nom: string } | null;
}

export interface PatientCourt {
  id: number;
  pseudonyme: string;
  sexe: "F" | "M";
  age: number | null;
}

export interface Patient extends PatientCourt {
  antecedents: Record<string, unknown>;
  dernier_examen?: string | null;
  identite?: { nom: string; prenom: string; numero_dossier: string };
  date_naissance?: string | null;
}

export interface ExamenResume {
  id: number;
  numero: string;
  date: string;
  cree_le: string;
  statut: Statut;
  priorite: Priorite | null;
  message: string | null;
  patient: PatientCourt;
  scores: Record<string, number>;
  au_dessus: string[];
  qualite: "acceptable" | "limite" | "insuffisante" | null;
  attente_min: number | null;
  assigne: { id: number; nom: string } | null;
  appareil: string;
  a_rapport: boolean;
  rapport_version: number | null;
}

export interface Defaut {
  code: string;
  libelle: string;
  conseil: string;
  gravite: "grave" | "leger";
}

export interface ControleQualite {
  id: number;
  verdict: "acceptable" | "limite" | "insuffisante";
  score: number;
  defauts: Defaut[];
  modele: string;
  force: boolean;
  motif_force: string | null;
  cree_le: string;
}

export interface Localisation {
  classe: string;
  boite: [number, number, number, number];
  confiance: number;
}

export interface Analyse {
  id: number;
  modele: { nom: string; version: string };
  resultats: { classe: string; score: number }[];
  localisations: Localisation[];
  classes_carte: string[];
  incertitude: number | null;
  abstention: boolean;
  seuils: Record<string, { valeur: number; version: string } | null>;
  au_dessus: string[];
  priorite: Priorite;
  regle: number;
  message: string;
  confiance: "elevee" | "moderee" | "faible" | null;
  duree_ms: number | null;
  forcee: boolean;
  cree_le: string;
}

export interface Validation {
  id: number;
  decision: "valide" | "modifie" | "rejete";
  corrections: { classes?: string[]; priorite?: string | null; zones?: unknown[]; classes_ia?: string[] };
  conclusion: string;
  conduite: string;
  motif_rejet: string | null;
  valideur: { id: number; nom: string; fonction: string } | null;
  version: number;
  lecture_aveugle: { impression: string; classes: string[] } | null;
  cree_le: string;
}

export interface Rapport {
  id: number;
  version: number;
  statut: "final" | "remplace";
  code: string;
  empreinte_contenu: string;
  empreinte_fichier: string;
  envoye_orthanc: boolean;
  nom_fichier: string;
  cree_le: string;
}

export interface ExamenDetail extends Omit<ExamenResume, "patient"> {
  patient: Patient;
  incidence: string;
  position: string;
  source: string;
  image_secondaire: boolean;
  contexte: Record<string, unknown>;
  largeur: number | null;
  hauteur: number | null;
  motif_annulation: string | null;
  analyse_forcee: boolean;
  motif_force: string | null;
  controles: ControleQualite[];
  masque_aveugle: boolean;
  lecture_aveugle: { impression: string; classes: string[]; cree_le: string } | null;
  analyses: Analyse[];
  validations: Validation[];
  rapports: Rapport[];
  autres_examens: { id: number; numero: string; date: string; statut: Statut }[];
}

export interface Echange {
  id: number;
  examen_id: number | null;
  question: string;
  reponse: string;
  sources: { document: string; section: string }[];
  brouillon: string | null;
  signale: boolean;
  mention: string;
  cree_le: string;
}
