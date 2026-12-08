import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { PackagePlus, RotateCcw } from "lucide-react";
import { Alerte, Bouton, Carte, Chargement, Erreur, TitrePage } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateHeure } from "../lib/format";

interface Modele {
  id: number;
  nom: string;
  version: string;
  tache: string;
  carte: { usage_prevu?: string; jeux_donnees?: string[]; limites?: string[] };
  metriques: Record<string, number>;
  statut: "actif" | "observation" | "archive";
  signature_ok: boolean;
  installe_le: string;
  active_le: string | null;
  accord_admin: boolean;
}

interface EtatIA {
  etat: string;
  file: number;
  service: { mode?: string; peripherique?: string; analyses?: number; temps_moyen_ms?: number | null; modeles?: string[] };
}

const TACHES: Record<string, string> = { qualite: "Contrôle qualité", segmentation: "Segmentation pulmonaire", classification: "Classification multi-label" };
const STATUTS = { actif: "Actif", observation: "En observation (shadow)", archive: "Archivé" };
const METRIQUES: Record<string, string> = { sensibilite_tb: "Sensibilité TB", specificite_tb: "Spécificité TB", auroc_tb: "AUROC TB", ece: "Erreur de calibration (ECE)", exactitude: "Exactitude", dice: "Dice" };

export default function Modeles() {
  const qc = useQueryClient();
  const { a } = useAuth();
  const m = useQuery({ queryKey: ["modeles"], queryFn: () => api.get<Modele[]>("/api/admin/modeles") });
  const ia = useQuery({ queryKey: ["ia"], queryFn: () => api.get<EtatIA>("/api/ia/etat") });
  const inv = () => qc.invalidateQueries({ queryKey: ["modeles"] });
  const action = useMutation({ mutationFn: ({ url, body }: { url: string; body?: unknown }) => api.post(url, body), onSuccess: inv });
  const installer = async (f?: File) => {
    if (!f) return;
    const fd = new FormData();
    fd.append("paquet", f);
    action.mutate({ url: "/api/admin/modeles/installer", body: fd });
  };

  return (
    <div className="p-6">
      <TitrePage
        titre="Modèles IA"
        sousTitre="Registre des modèles installés sur le serveur Edge"
        actions={
          a("referent_ia") && (
            <label className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-md bg-nuit-900 px-4 text-sm font-medium text-white hover:bg-nuit-800">
              <PackagePlus size={16} /> Installer un paquet signé
              <input type="file" accept=".json,.africxr" className="sr-only" onChange={(e) => installer(e.target.files?.[0])} />
            </label>
          )
        }
      />
      <Alerte ton="info">
        Un modèle ne s'active jamais automatiquement : installation d'un paquet signé par KcoMat, passage en observation (analyse en parallèle sans être montrée aux médecins), comparaison, puis activation avec l'accord de l'administrateur. Un paquet non signé est refusé.
      </Alerte>
      {action.error && <div className="mt-4"><Erreur erreur={action.error} /></div>}

      <Carte titre="État du service d'inférence" className="mt-5">
        {ia.data ? (
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm md:grid-cols-5">
            <div><dt className="text-xs text-graphite-500">État</dt><dd className="font-medium">{{ disponible: "Disponible", occupe: "Occupé", hors_service: "Hors service" }[ia.data.etat] ?? ia.data.etat}</dd></div>
            <div><dt className="text-xs text-graphite-500">Périphérique</dt><dd>{ia.data.service.peripherique?.toUpperCase() ?? "—"}</dd></div>
            <div><dt className="text-xs text-graphite-500">Analyses depuis le démarrage</dt><dd className="tabular">{ia.data.service.analyses ?? "—"}</dd></div>
            <div><dt className="text-xs text-graphite-500">Temps moyen</dt><dd className="tabular">{ia.data.service.temps_moyen_ms ? `${ia.data.service.temps_moyen_ms} ms` : "—"}</dd></div>
            <div><dt className="text-xs text-graphite-500">Mode</dt><dd>{ia.data.service.mode ?? "—"}</dd></div>
          </dl>
        ) : <Chargement />}
      </Carte>

      {m.isLoading ? <Chargement /> : (
        <div className="mt-5 space-y-5">
          {Object.entries(TACHES).map(([tache, libelle]) => {
            const liste = m.data?.filter((x) => x.tache === tache) ?? [];
            if (!liste.length) return null;
            return (
              <Carte
                key={tache}
                titre={libelle}
                actions={a("referent_ia") && liste.some((x) => x.statut === "archive" && x.active_le) && (
                  <Bouton taille="sm" variante="fantome" icone={<RotateCcw size={14} />} onClick={() => action.mutate({ url: `/api/admin/modeles/${tache}/revenir` })}>Revenir à la version précédente</Bouton>
                )}
              >
                <div className="grid gap-4 lg:grid-cols-2">
                  {liste.map((x) => (
                    <div key={x.id} className={clsx("rounded-md border p-4", x.statut === "actif" ? "border-nuit-900" : "border-graphite-200")}>
                      <div className="flex items-start justify-between">
                        <div>
                          <div className="font-mono font-semibold">{x.nom} {x.version}</div>
                          <div className="text-xs text-graphite-500">Installé le {dateHeure(x.installe_le)}{x.active_le && ` · activé le ${dateHeure(x.active_le)}`}</div>
                        </div>
                        <span className={clsx("rounded px-2 py-0.5 text-xs", x.statut === "actif" ? "bg-nuit-900 text-white" : x.statut === "observation" ? "bg-bleu-100 text-bleu-700" : "bg-graphite-100 text-graphite-500")}>{STATUTS[x.statut]}</span>
                      </div>
                      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm tabular">
                        {Object.entries(x.metriques).map(([k, v]) => (
                          <div key={k} className="contents"><dt className="text-graphite-500">{METRIQUES[k] ?? k}</dt><dd>{String(v).replace(".", ",")}</dd></div>
                        ))}
                      </dl>
                      {x.carte.usage_prevu && <p className="mt-3 text-xs"><b>Usage prévu :</b> {x.carte.usage_prevu}</p>}
                      {x.carte.limites && <p className="text-xs"><b>Limites connues :</b> {x.carte.limites.join(" ; ")}</p>}
                      <p className="mt-1 text-xs text-graphite-500">Signature : {x.signature_ok ? "vérifiée" : "absente"} · Accord administrateur : {x.accord_admin ? "oui" : "non"}</p>
                      <div className="mt-3 flex flex-wrap gap-2">
                        {a("admin") && x.statut === "observation" && !x.accord_admin && <Bouton taille="sm" onClick={() => action.mutate({ url: `/api/admin/modeles/${x.id}/accord` })}>Donner mon accord</Bouton>}
                        {a("referent_ia") && x.statut === "observation" && <Bouton taille="sm" variante="primaire" disabled={!x.accord_admin} title={!x.accord_admin ? "Accord de l'administrateur requis" : undefined} onClick={() => action.mutate({ url: `/api/admin/modeles/${x.id}/statut`, body: { statut: "actif" } })}>Activer</Bouton>}
                        {a("referent_ia") && x.statut === "archive" && <Bouton taille="sm" onClick={() => action.mutate({ url: `/api/admin/modeles/${x.id}/statut`, body: { statut: "observation" } })}>Passer en observation</Bouton>}
                        {a("referent_ia") && x.statut === "observation" && <Bouton taille="sm" variante="fantome" onClick={() => action.mutate({ url: `/api/admin/modeles/${x.id}/statut`, body: { statut: "archive" } })}>Archiver</Bouton>}
                      </div>
                    </div>
                  ))}
                </div>
              </Carte>
            );
          })}
        </div>
      )}
    </div>
  );
}
