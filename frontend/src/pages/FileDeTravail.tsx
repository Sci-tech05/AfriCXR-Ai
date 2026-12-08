import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Download, FileDown, FilePlus2, Search, UserCheck } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { BadgePriorite, BadgeStatut, Bouton, Carte, Chargement, Erreur, Input, Select, Tableau, TitrePage, Vide, td, th } from "../components/ui";
import { api, qs, telecharger } from "../lib/api";
import { useAuth } from "../lib/auth";
import { LIBELLE_PRIORITE, LIBELLE_STATUT, duree, heure, score } from "../lib/format";
import type { ExamenResume, Priorite, Statut } from "../lib/types";

interface FileData {
  examens: ExamenResume[];
  compteurs: Record<string, number>;
  file_ia: number;
}

const COMPTEURS: { cle: string; label: string; filtre: { statut?: string; priorite?: string }; accent?: boolean }[] = [
  { cle: "a_valider", label: "À valider", filtre: { statut: "a_valider" } },
  { cle: "urgents", label: "Urgents", filtre: { priorite: "urgent" }, accent: true },
  { cle: "prioritaires", label: "Prioritaires", filtre: { priorite: "prioritaire" }, accent: true },
  { cle: "qualite_insuffisante", label: "Qualité insuffisante", filtre: { statut: "qualite_insuffisante" } },
  { cle: "non_concluants", label: "Non concluants", filtre: { statut: "non_concluant" } },
  { cle: "valides_jour", label: "Validés du jour", filtre: { statut: "valide,modifie,rejete" } },
];

function Score({ e, classe }: { e: ExamenResume; classe: string }) {
  const v = e.scores[classe];
  if (v === undefined) return <span className="text-graphite-400">—</span>;
  const haut = e.au_dessus.includes(classe);
  return <span className={clsx("tabular", haut ? "font-semibold text-accent-700" : "text-graphite-700")}>{score(v)}</span>;
}

export default function FileDeTravail() {
  const { a, session } = useAuth();
  const nav = useNavigate();
  const qc = useQueryClient();
  const [statut, setStatut] = useState("");
  const [priorite, setPriorite] = useState("");
  const [jour, setJour] = useState("");
  const [assigne, setAssigne] = useState("");
  const [mes, setMes] = useState(false);
  const [q, setQ] = useState("");
  const clinique = a("medecin", "radiologue", "personnel");

  const pros = useQuery({ queryKey: ["valideurs"], queryFn: () => api.get<{ id: number; nom: string }[]>("/api/admin/valideurs") });
  const file = useQuery({
    queryKey: ["file", statut, priorite, jour, assigne, mes, q],
    queryFn: () =>
      api.get<FileData>(`/api/file-de-travail${qs({ statut, priorite, jour, assigne, mes_examens: mes, q })}`),
    refetchInterval: 30_000,
  });
  const assigner = useMutation({
    mutationFn: (id: number) => api.post(`/api/examens/${id}/assigner`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["file"] }),
  });

  const filtrer = (f: { statut?: string; priorite?: string }) => {
    setStatut(f.statut ?? "");
    setPriorite(f.priorite ?? "");
  };

  return (
    <div className="p-6">
      <TitrePage
        titre="File de travail"
        sousTitre={`Examens du jour et examens en attente — ${session?.etablissement?.nom ?? ""}`}
        actions={
          clinique && (
            <>
              <Bouton icone={<Download size={16} />} onClick={() => telecharger("/api/file-de-travail/export.csv", "file_de_travail.csv")}>
                Exporter la liste
              </Bouton>
              <Bouton variante="primaire" icone={<FilePlus2 size={16} />} onClick={() => nav("/examens/nouveau")}>
                Nouvel examen
              </Bouton>
            </>
          )
        }
      />

      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {COMPTEURS.map((c) => {
          const n = file.data?.compteurs[c.cle] ?? 0;
          const actif = (c.filtre.statut ?? "") === statut && (c.filtre.priorite ?? "") === priorite;
          return (
            <button
              key={c.cle}
              onClick={() => (actif ? filtrer({}) : filtrer(c.filtre))}
              className={clsx(
                "rounded-lg border bg-white px-4 py-3 text-left transition-colors hover:border-nuit-600",
                actif ? "border-nuit-900 ring-1 ring-nuit-900" : "border-graphite-200",
              )}
            >
              <div className={clsx("text-2xl font-semibold tabular", c.accent && n > 0 ? "text-accent-700" : "text-nuit-900")}>{n}</div>
              <div className="text-xs text-graphite-500">{c.label}</div>
            </button>
          );
        })}
      </div>

      <Carte>
        <div className="-m-4 mb-0 flex flex-wrap items-end gap-3 border-b border-graphite-200 p-4">
          <div className="relative min-w-56 flex-1">
            <Search size={16} className="absolute top-3 left-3 text-graphite-400" />
            <Input className="pl-9" placeholder="Pseudonyme ou n° d'examen" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher" />
          </div>
          <Select value={statut} onChange={(e) => setStatut(e.target.value)} className="w-48" aria-label="Statut">
            <option value="">Tous les statuts</option>
            {(Object.keys(LIBELLE_STATUT) as Statut[]).map((s) => (
              <option key={s} value={s}>{LIBELLE_STATUT[s]}</option>
            ))}
          </Select>
          <Select value={priorite} onChange={(e) => setPriorite(e.target.value)} className="w-44" aria-label="Priorité">
            <option value="">Toutes priorités</option>
            {(Object.keys(LIBELLE_PRIORITE) as Priorite[]).map((p) => (
              <option key={p} value={p}>{LIBELLE_PRIORITE[p]}</option>
            ))}
          </Select>
          <Input type="date" value={jour} onChange={(e) => setJour(e.target.value)} className="w-40" aria-label="Date" />
          <Select value={assigne} onChange={(e) => setAssigne(e.target.value)} className="w-48" aria-label="Professionnel">
            <option value="">Tous les professionnels</option>
            {pros.data?.map((p) => (
              <option key={p.id} value={p.id}>{p.nom}</option>
            ))}
          </Select>
          <label className="flex h-10 items-center gap-2 text-sm text-graphite-700">
            <input type="checkbox" checked={mes} onChange={(e) => setMes(e.target.checked)} className="accent-nuit-900" /> Mes examens
          </label>
        </div>
        <div className="-mx-4 -mb-4">
          {file.isLoading ? (
            <Chargement />
          ) : file.error ? (
            <div className="p-4"><Erreur erreur={file.error} /></div>
          ) : !file.data?.examens.length ? (
            <Vide>Aucun examen ne correspond aux filtres.</Vide>
          ) : (
            <Tableau>
              <thead>
                <tr>
                  <th className={th}>Priorité</th>
                  <th className={th}>Patient</th>
                  <th className={th}>Examen</th>
                  <th className={th}>Heure</th>
                  <th className={th}>Statut</th>
                  <th className={clsx(th, "text-right")}>TB</th>
                  <th className={clsx(th, "text-right")}>Pneumonie</th>
                  <th className={clsx(th, "text-right")}>Attente</th>
                  <th className={th}>Assigné</th>
                  <th className={th}></th>
                </tr>
              </thead>
              <tbody>
                {file.data.examens.map((e) => (
                  <tr
                    key={e.id}
                    className={clsx("cursor-pointer hover:bg-graphite-50", e.priorite === "urgent" && "bg-accent-100/40")}
                    onClick={() => nav(e.statut === "qualite_insuffisante" ? `/examens/${e.id}/qualite` : `/examens/${e.id}`)}
                  >
                    <td className={td}><BadgePriorite priorite={e.priorite} /></td>
                    <td className={td}>
                      <div className="font-mono text-[13px] font-medium whitespace-nowrap text-nuit-900">{e.patient.pseudonyme}</div>
                      <div className="text-xs text-graphite-500">{e.patient.sexe} · {e.patient.age ?? "?"} ans</div>
                    </td>
                    <td className={clsx(td, "font-mono text-[13px] whitespace-nowrap text-graphite-700")}>{e.numero}</td>
                    <td className={clsx(td, "tabular")}>{heure(e.cree_le)}</td>
                    <td className={td}>
                      <BadgeStatut statut={e.statut} />
                      {e.message && e.statut !== "valide" && <div className="mt-0.5 max-w-64 truncate text-xs text-graphite-500" title={e.message}>{e.message}</div>}
                    </td>
                    <td className={clsx(td, "text-right")}><Score e={e} classe="tuberculose" /></td>
                    <td className={clsx(td, "text-right")}><Score e={e} classe="pneumonie" /></td>
                    <td className={clsx(td, "text-right tabular text-graphite-700")}>{duree(e.attente_min)}</td>
                    <td className={clsx(td, "text-graphite-700")}>{e.assigne?.nom ?? "—"}</td>
                    <td className={clsx(td, "text-right whitespace-nowrap")} onClick={(ev) => ev.stopPropagation()}>
                      {clinique && !e.assigne && !["valide", "modifie", "rejete", "annule"].includes(e.statut) && (
                        <Bouton taille="sm" variante="fantome" icone={<UserCheck size={15} />} onClick={() => assigner.mutate(e.id)} title="Prendre en charge">
                          Prendre
                        </Bouton>
                      )}
                      {e.a_rapport && clinique && (
                        <Bouton
                          taille="sm"
                          variante="fantome"
                          icone={<FileDown size={15} />}
                          title="Télécharger le rapport validé"
                          onClick={() => telecharger(`/api/examens/${e.id}/rapport.pdf`, `AfriCXR_${e.numero}_v${e.rapport_version}.pdf`)}
                        >
                          PDF
                        </Bouton>
                      )}
                      <Link to={`/examens/${e.id}`} className="sr-only">Ouvrir {e.numero}</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Tableau>
          )}
        </div>
      </Carte>
      <p className="mt-3 text-xs text-graphite-500">
        Tri : Urgent, Prioritaire, Non concluant, Qualité insuffisante, Standard, puis heure d'arrivée. « Standard » ne signifie jamais « normal » : tout examen doit être validé par un professionnel.
      </p>
    </div>
  );
}
