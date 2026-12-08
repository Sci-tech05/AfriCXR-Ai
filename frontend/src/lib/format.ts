import type { Priorite, Role, Statut } from "./types";

export const CLASSES = [
  "tuberculose",
  "pneumonie",
  "opacite_pulmonaire",
  "epanchement_pleural",
  "pneumothorax",
  "cardiomegalie",
] as const;

export const LIBELLE_CLASSE: Record<string, string> = {
  tuberculose: "Tuberculose",
  pneumonie: "Pneumonie",
  opacite_pulmonaire: "Opacité pulmonaire",
  epanchement_pleural: "Épanchement pleural",
  pneumothorax: "Pneumothorax",
  cardiomegalie: "Cardiomégalie",
};

export const LIBELLE_STATUT: Record<Statut, string> = {
  recu: "Reçu",
  qualite_insuffisante: "Qualité insuffisante",
  en_analyse: "En cours d'analyse",
  non_concluant: "Non concluant",
  a_valider: "À valider",
  valide: "Validé",
  modifie: "Modifié",
  rejete: "Rejeté",
  annule: "Annulé",
};

export const LIBELLE_PRIORITE: Record<Priorite, string> = {
  urgent: "Urgent",
  prioritaire: "Prioritaire",
  standard: "Standard",
  non_concluant: "Non concluant",
  qualite_insuffisante: "Qualité insuffisante",
};

export const LIBELLE_ROLE: Record<Role, string> = {
  medecin: "Médecin",
  radiologue: "Radiologue",
  personnel: "Personnel de santé",
  admin: "Administrateur",
  referent_ia: "Référent IA",
  chercheur: "Chercheur / annotateur",
};

export const LIBELLE_CONFIANCE: Record<string, string> = { elevee: "élevée", moderee: "modérée", faible: "faible" };

/** Scores : probabilités calibrées, deux décimales, virgule française. */
export function score(x: number | null | undefined): string {
  if (x === null || x === undefined) return "—";
  return x.toFixed(2).replace(".", ",");
}

export function dateHeure(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function heure(iso: string): string {
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : iso + "Z");
  return d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

export function duree(min: number | null): string {
  if (min === null) return "—";
  if (min < 60) return `${min} min`;
  const h = Math.floor(min / 60);
  if (h < 48) return `${h} h ${String(min % 60).padStart(2, "0")}`;
  return `${Math.floor(h / 24)} j`;
}

export function sexeAge(sexe: string, age: number | null): string {
  return `${sexe} · ${age ?? "?"} ans`;
}
