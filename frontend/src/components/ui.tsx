import clsx from "clsx";
import { X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { LIBELLE_PRIORITE, LIBELLE_STATUT } from "../lib/format";
import type { Priorite, Statut } from "../lib/types";

type Variante = "primaire" | "secondaire" | "fantome" | "priorite" | "lien";

export function Bouton({
  variante = "secondaire",
  taille = "md",
  className,
  icone,
  children,
  ...p
}: ButtonHTMLAttributes<HTMLButtonElement> & { variante?: Variante; taille?: "sm" | "md"; icone?: ReactNode }) {
  return (
    <button
      {...p}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50",
        taille === "sm" ? "h-8 px-3 text-sm" : "h-10 px-4 text-sm",
        variante === "primaire" && "bg-nuit-900 text-white hover:bg-nuit-800",
        variante === "secondaire" && "border border-graphite-200 bg-white text-graphite-900 hover:bg-graphite-100",
        variante === "fantome" && "text-graphite-700 hover:bg-graphite-100",
        variante === "priorite" && "bg-accent-600 text-white hover:bg-accent-700",
        variante === "lien" && "h-auto px-0 text-bleu-700 hover:underline",
        className,
      )}
    >
      {icone}
      {children}
    </button>
  );
}

export function Carte({ titre, actions, children, className }: { titre?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={clsx("rounded-lg border border-graphite-200 bg-white", className)}>
      {(titre || actions) && (
        <header className="flex items-center justify-between gap-3 border-b border-graphite-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-nuit-900">{titre}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function TitrePage({ titre, sousTitre, actions }: { titre: string; sousTitre?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-nuit-900">{titre}</h1>
        {sousTitre && <p className="mt-0.5 text-sm text-graphite-500">{sousTitre}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Champ({ label, aide, erreur, children, className }: { label: string; aide?: string; erreur?: string; children: ReactNode; className?: string }) {
  return (
    <label className={clsx("block", className)}>
      <span className="mb-1 block text-sm font-medium text-graphite-700">{label}</span>
      {children}
      {aide && !erreur && <span className="mt-1 block text-xs text-graphite-500">{aide}</span>}
      {erreur && <span className="mt-1 block text-xs text-accent-700">{erreur}</span>}
    </label>
  );
}

const champCls =
  "rounded-md border border-graphite-200 bg-white px-3 text-sm text-graphite-900 placeholder:text-graphite-400 focus:border-bleu-600 focus:outline-none focus:ring-2 focus:ring-bleu-100 disabled:bg-graphite-100";

/** Pleine largeur par défaut, sauf si une largeur explicite (w-…) est fournie. */
function largeur(className?: string) {
  return className && /(^|\s)w-/.test(className) ? "" : "w-full";
}

export function Input(p: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...p} className={clsx(champCls, "h-10", largeur(p.className), p.className)} />;
}
export function Select(p: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...p} className={clsx(champCls, "h-10", largeur(p.className), p.className)} />;
}
export function Textarea(p: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...p} className={clsx(champCls, "py-2", largeur(p.className), p.className)} />;
}

export function Case({ label, ...p }: InputHTMLAttributes<HTMLInputElement> & { label: ReactNode }) {
  return (
    <label className="flex cursor-pointer items-start gap-2 text-sm text-graphite-700">
      <input type="checkbox" {...p} className="mt-0.5 h-4 w-4 rounded border-graphite-300 accent-nuit-900" />
      <span>{label}</span>
    </label>
  );
}

export function BadgeStatut({ statut }: { statut: Statut }) {
  const cls: Record<Statut, string> = {
    recu: "bg-graphite-100 text-graphite-700",
    en_analyse: "bg-bleu-100 text-bleu-700",
    a_valider: "bg-nuit-900 text-white",
    qualite_insuffisante: "bg-ambre-100 text-ambre-700 ring-1 ring-ambre-700/30",
    non_concluant: "bg-ambre-100 text-ambre-700 ring-1 ring-ambre-700/30",
    valide: "bg-sauge-100 text-sauge-700",
    modifie: "bg-sauge-100 text-sauge-700",
    rejete: "bg-graphite-200 text-graphite-700",
    annule: "bg-graphite-100 text-graphite-500 line-through",
  };
  return <span className={clsx("inline-flex items-center rounded px-2 py-0.5 text-xs font-medium whitespace-nowrap", cls[statut])}>{LIBELLE_STATUT[statut]}</span>;
}

/** La couleur d'accent est réservée à la priorité clinique. */
export function BadgePriorite({ priorite, grand }: { priorite: Priorite | null; grand?: boolean }) {
  if (!priorite) return <span className="text-xs text-graphite-400">—</span>;
  const cls: Record<Priorite, string> = {
    urgent: "bg-accent-600 text-white",
    prioritaire: "bg-accent-100 text-accent-700 ring-1 ring-accent-600/40",
    standard: "bg-graphite-100 text-graphite-700",
    non_concluant: "bg-ambre-100 text-ambre-700",
    qualite_insuffisante: "bg-ambre-100 text-ambre-700",
  };
  return (
    <span className={clsx("inline-flex items-center rounded font-semibold whitespace-nowrap uppercase tracking-wide", grand ? "px-3 py-1 text-sm" : "px-2 py-0.5 text-[11px]", cls[priorite])}>
      {LIBELLE_PRIORITE[priorite]}
    </span>
  );
}

export function Alerte({ ton = "info", titre, children }: { ton?: "info" | "attention" | "priorite"; titre?: string; children: ReactNode }) {
  return (
    <div
      className={clsx(
        "rounded-md border-l-4 px-4 py-3 text-sm",
        ton === "info" && "border-bleu-600 bg-bleu-100/60 text-nuit-900",
        ton === "attention" && "border-ambre-700 bg-ambre-100 text-graphite-900",
        ton === "priorite" && "border-accent-600 bg-accent-100 text-graphite-900",
      )}
      role={ton === "info" ? "status" : "alert"}
    >
      {titre && <p className="mb-0.5 font-semibold">{titre}</p>}
      <div>{children}</div>
    </div>
  );
}

export function Modale({ ouvert, titre, onFermer, children, pied }: { ouvert: boolean; titre: string; onFermer: () => void; children: ReactNode; pied?: ReactNode }) {
  useEffect(() => {
    if (!ouvert) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onFermer();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [ouvert, onFermer]);
  if (!ouvert) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-nuit-950/50 p-4" onMouseDown={onFermer}>
      <div role="dialog" aria-modal="true" aria-label={titre} className="w-full max-w-lg rounded-lg bg-white shadow-xl" onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center justify-between border-b border-graphite-200 px-5 py-3">
          <h2 className="font-semibold text-nuit-900">{titre}</h2>
          <button onClick={onFermer} className="rounded p-1 text-graphite-500 hover:bg-graphite-100" aria-label="Fermer">
            <X size={18} />
          </button>
        </header>
        <div className="space-y-4 px-5 py-4">{children}</div>
        {pied && <footer className="flex justify-end gap-2 border-t border-graphite-200 px-5 py-3">{pied}</footer>}
      </div>
    </div>
  );
}

export function Chargement({ texte = "Chargement…" }: { texte?: string }) {
  return (
    <div className="flex items-center gap-2 p-6 text-sm text-graphite-500">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-graphite-300 border-t-nuit-900" />
      {texte}
    </div>
  );
}

export function Erreur({ erreur }: { erreur: unknown }) {
  if (!erreur) return null;
  return <Alerte ton="attention">{erreur instanceof Error ? erreur.message : String(erreur)}</Alerte>;
}

export function Vide({ children }: { children: ReactNode }) {
  return <p className="px-4 py-10 text-center text-sm text-graphite-500">{children}</p>;
}

export function Tableau({ children }: { children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm tabular">{children}</table>
    </div>
  );
}
export const th = "border-b border-graphite-200 bg-graphite-50 px-3 py-2 text-xs font-semibold uppercase tracking-wide text-graphite-500";
export const td = "border-b border-graphite-100 px-3 py-2.5 align-middle";
