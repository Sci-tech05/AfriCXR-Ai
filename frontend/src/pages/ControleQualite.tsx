import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRight, ImageUp, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Alerte, BadgeStatut, Bouton, Carte, Chargement, Champ, Erreur, Modale, Textarea, TitrePage } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { score } from "../lib/format";
import type { ExamenDetail } from "../lib/types";
import { useImageProtegee } from "../lib/useImage";

const VERDICT = {
  acceptable: { label: "Acceptable", cls: "bg-sauge-100 text-sauge-700" },
  limite: { label: "Limite", cls: "bg-ambre-100 text-ambre-700" },
  insuffisante: { label: "Insuffisante", cls: "bg-ambre-100 text-ambre-700 ring-2 ring-ambre-700/40" },
};

export default function ControleQualite() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { a } = useAuth();
  const [forcer, setForcer] = useState(false);
  const [motif, setMotif] = useState("");
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const ex = useQuery({
    queryKey: ["examen", Number(id)],
    queryFn: () => api.get<ExamenDetail>(`/api/examens/${id}`),
    refetchInterval: (q) => (q.state.data && ["recu", "en_analyse"].includes(q.state.data.statut) ? 1500 : false),
  });
  const { src } = useImageProtegee(ex.data ? `/api/examens/${id}/image?v=${ex.data.controles.length}` : null);

  if (ex.isLoading) return <Chargement />;
  if (ex.error || !ex.data) return <div className="p-6"><Erreur erreur={ex.error} /></div>;
  const e = ex.data;
  const q = e.controles[e.controles.length - 1];
  const enCours = ["recu", "en_analyse"].includes(e.statut) && e.analyses.length === 0;

  const reimporter = async (f: File | undefined) => {
    if (!f) return;
    setErreur(null);
    const fd = new FormData();
    fd.append("image", f);
    try {
      await api.post(`/api/examens/${id}/image`, fd);
      qc.invalidateQueries({ queryKey: ["examen", Number(id)] });
    } catch (err) {
      setErreur(err instanceof Error ? err.message : "Échec");
    }
  };

  const forcerAnalyse = async () => {
    setEnvoi(true);
    setErreur(null);
    try {
      await api.post(`/api/examens/${id}/analyser`, { motif });
      setForcer(false);
      qc.invalidateQueries({ queryKey: ["examen", Number(id)] });
    } catch (err) {
      setErreur(err instanceof Error ? err.message : "Échec");
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <div className="p-6">
      <TitrePage
        titre="Contrôle qualité"
        sousTitre={<><span className="font-mono">{e.numero}</span> · <span className="font-mono">{e.patient.pseudonyme}</span> · {e.patient.sexe} · {e.patient.age ?? "?"} ans</>}
        actions={<BadgeStatut statut={e.statut} />}
      />
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_420px]">
        <div className="flex min-h-[420px] items-center justify-center rounded-lg bg-nuit-950 p-3">
          {src ? <img src={src} alt="Radiographie importée" className="max-h-[70vh] object-contain" /> : <Chargement texte="Chargement de l'image…" />}
        </div>
        <div className="space-y-4">
          {enCours || !q ? (
            <Carte titre="Contrôle en cours">
              <div className="flex items-center gap-3 text-sm text-graphite-700">
                <span className="h-5 w-5 animate-spin rounded-full border-2 border-graphite-300 border-t-nuit-900" />
                {e.analyse_forcee
                  ? "Analyse forcée en cours…"
                  : "Image reçue : contrôle qualité puis analyse automatiques en cours. Vous pouvez quitter cette page, vous serez notifié."}
              </div>
              <Link to="/" className="mt-4 inline-block text-sm text-bleu-700 hover:underline">Retour à la file de travail</Link>
            </Carte>
          ) : (
            <>
              <Carte titre="Verdict">
                <div className="flex items-center gap-4">
                  <span className={clsx("rounded-md px-4 py-2 text-lg font-semibold", VERDICT[q.verdict].cls)}>{VERDICT[q.verdict].label}</span>
                  <div className="text-sm text-graphite-700">
                    Score de qualité <b className="tabular text-nuit-900">{score(q.score)}</b>
                    <div className="text-xs text-graphite-500">{q.modele}</div>
                  </div>
                </div>
                {q.force && <Alerte ton="attention" titre="Analyse forcée">Motif : {q.motif_force}. Le rapport mentionnera l'avertissement qualité.</Alerte>}
              </Carte>
              <Carte titre="Défauts détectés">
                {q.defauts.length === 0 ? (
                  <p className="text-sm text-graphite-700">Aucun défaut détecté.</p>
                ) : (
                  <ul className="space-y-3">
                    {q.defauts.map((d) => (
                      <li key={d.code} className="text-sm">
                        <div className="flex items-center gap-2 font-medium">
                          <span className={clsx("h-2 w-2 rounded-full", d.gravite === "grave" ? "bg-ambre-700" : "bg-graphite-400")} />
                          {d.libelle}
                          <span className="text-xs font-normal text-graphite-500">({d.gravite === "grave" ? "bloquant" : "mineur"})</span>
                        </div>
                        <p className="ml-4 text-graphite-700">Conseil d'acquisition : {d.conseil}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </Carte>
              {erreur && <Alerte ton="attention">{erreur}</Alerte>}
              {e.statut === "qualite_insuffisante" ? (
                <Carte titre="Que faire ?">
                  <p className="mb-3 text-sm text-graphite-700">Aucun score n'est produit pour une image insuffisante. Nouvelle acquisition recommandée.</p>
                  <div className="flex flex-wrap gap-2">
                    <label className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-md bg-nuit-900 px-4 text-sm font-medium text-white hover:bg-nuit-800">
                      <ImageUp size={16} /> Importer une nouvelle image
                      <input type="file" accept=".dcm,image/png,image/jpeg" className="sr-only" onChange={(ev) => reimporter(ev.target.files?.[0])} />
                    </label>
                    {a("radiologue") && (
                      <Bouton icone={<ShieldAlert size={16} />} onClick={() => setForcer(true)}>Forcer l'analyse (motif)</Bouton>
                    )}
                    <Bouton variante="fantome" onClick={() => nav(`/examens/${id}`)}>Lecture humaine seule</Bouton>
                  </div>
                </Carte>
              ) : (
                <div className="flex justify-end gap-2">
                  {q.verdict === "limite" && <Alerte ton="attention">Image limite : l'analyse a été produite mais doit être lue avec prudence.</Alerte>}
                  <Bouton
                    variante="primaire"
                    icone={<ArrowRight size={16} />}
                    onClick={async () => {
                      if (q.verdict === "limite") await api.post(`/api/examens/${id}/poursuivre`).catch(() => undefined);
                      nav(`/examens/${id}`);
                    }}
                  >
                    {q.verdict === "limite" ? "Poursuivre vers la lecture" : "Ouvrir le poste de lecture"}
                  </Bouton>
                </div>
              )}
            </>
          )}
        </div>
      </div>
      <Modale
        ouvert={forcer}
        titre="Forcer l'analyse d'une image refusée"
        onFermer={() => setForcer(false)}
        pied={
          <>
            <Bouton onClick={() => setForcer(false)}>Annuler</Bouton>
            <Bouton variante="primaire" disabled={motif.trim().length < 5 || envoi} onClick={forcerAnalyse}>Forcer l'analyse</Bouton>
          </>
        }
      >
        <Alerte ton="attention">Les scores obtenus sur une image insuffisante sont peu fiables. L'avertissement qualité figurera sur le rapport et l'action est journalisée.</Alerte>
        <Champ label="Motif (obligatoire)">
          <Textarea rows={3} value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="ex. urgence clinique, nouvelle acquisition impossible" />
        </Champ>
      </Modale>
    </div>
  );
}
