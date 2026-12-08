import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Printer, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import { Alerte, BadgeStatut, Bouton, Carte, Chargement, Erreur, TitrePage } from "../components/ui";
import { api, telecharger } from "../lib/api";
import { useAuth } from "../lib/auth";
import { LIBELLE_CLASSE, LIBELLE_CONFIANCE, LIBELLE_PRIORITE, dateHeure, score } from "../lib/format";
import type { ExamenDetail } from "../lib/types";
import { useImageProtegee } from "../lib/useImage";

const MENTION =
  "Ce document est issu d'un outil d'aide à la décision. Le résultat de l'IA ne constitue pas un diagnostic ; la conclusion engage le professionnel signataire. Toute suspicion de tuberculose doit être confirmée par un test biologique.";

/** Aperçu non téléchargeable, filigrané, tant que l'analyse n'est pas validée. */
function ApercuNonValide({ e }: { e: ExamenDetail }) {
  const { session } = useAuth();
  const a = e.analyses[e.analyses.length - 1];
  const q = e.controles[e.controles.length - 1];
  const { src } = useImageProtegee(`/api/examens/${e.id}/image`);
  return (
    <div className="relative mx-auto max-w-3xl overflow-hidden rounded border border-graphite-200 bg-white p-10 text-sm shadow-sm select-none" onContextMenu={(ev) => ev.preventDefault()}>
      <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
        <span className="-rotate-30 text-center text-4xl font-bold leading-tight text-accent-600/25">
          NON VALIDÉ<br />NE PAS UTILISER<br />POUR LA DÉCISION
        </span>
      </div>
      <div className="mb-4 flex justify-between">
        <div>
          <div className="font-semibold text-nuit-900">{session?.etablissement?.nom}</div>
        </div>
        <div className="text-right font-mono text-xs">{e.numero}<br />Aperçu</div>
      </div>
      <h2 className="mb-3 text-lg font-semibold text-nuit-900">Compte rendu d'aide à la lecture — radiographie thoracique</h2>
      <div className="mb-3 grid grid-cols-2 gap-1 rounded bg-graphite-100 p-3">
        <span>Patient : {e.patient.identite?.nom} {e.patient.identite?.prenom} ({e.patient.pseudonyme})</span>
        <span>N° d'examen : {e.numero}</span>
        <span>Sexe / âge : {e.patient.sexe} / {e.patient.age ?? "?"} ans</span>
        <span>Date : {dateHeure(e.date)}</span>
      </div>
      <p className="mb-3">Qualité : {q ? `${q.verdict} (${score(q.score)})` : "—"}</p>
      {src && <img src={src} alt="" className="mb-3 h-48 rounded bg-black object-contain" />}
      {!a ? (
        <p>Aucune analyse IA.</p>
      ) : a.abstention ? (
        <p>Analyse non concluante — lecture humaine requise.</p>
      ) : (
        <table className="mb-3 w-full tabular">
          <tbody>
            {a.resultats.map((r) => (
              <tr key={r.classe} className={a.au_dessus.includes(r.classe) ? "font-semibold text-accent-700" : ""}>
                <td>{LIBELLE_CLASSE[r.classe]}</td>
                <td className="text-right">{score(r.score)}</td>
                <td className="text-right">seuil {score(a.seuils[r.classe]?.valeur)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {a && !a.abstention && (
        <p className="mb-3">Confiance : {a.confiance ? LIBELLE_CONFIANCE[a.confiance] : "—"} · Priorité : {LIBELLE_PRIORITE[a.priorite]}</p>
      )}
      <p className="mb-3 italic text-graphite-500">Lecture du professionnel : en attente de validation.</p>
      <p className="border-l-4 border-accent-600 bg-graphite-100 p-2 text-xs">{MENTION}</p>
    </div>
  );
}

export default function RapportPage() {
  const { id } = useParams();
  const qc = useQueryClient();
  const ex = useQuery({ queryKey: ["examen", Number(id)], queryFn: () => api.get<ExamenDetail>(`/api/examens/${id}`) });
  const [version, setVersion] = useState<number | null>(null);
  const [pdf, setPdf] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ton: "info" | "attention"; texte: string } | null>(null);
  const frame = useRef<HTMLIFrameElement>(null);

  const e = ex.data;
  const rapports = e?.rapports ?? [];
  const courant = rapports.find((r) => r.version === version) ?? rapports[rapports.length - 1];

  useEffect(() => {
    if (!courant) return;
    let url: string | null = null;
    let actif = true;
    api.blob(`/api/examens/${id}/rapport.pdf?version=${courant.version}`).then((b) => {
      if (!actif) return;
      url = URL.createObjectURL(new Blob([b], { type: "application/pdf" }));
      setPdf(url);
    });
    return () => {
      actif = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, courant]);

  if (ex.isLoading) return <Chargement />;
  if (ex.error || !e) return <div className="p-6"><Erreur erreur={ex.error} /></div>;

  const imprimer = async () => {
    await api.blob(`/api/examens/${id}/rapport.pdf?version=${courant!.version}&impression=true`).catch(() => undefined);
    frame.current?.contentWindow?.print();
  };
  const orthanc = async () => {
    try {
      await api.post(`/api/examens/${id}/rapport/orthanc`);
      setMsg({ ton: "info", texte: "Rapport envoyé vers le dossier d'imagerie (Orthanc)." });
      qc.invalidateQueries({ queryKey: ["examen", Number(id)] });
    } catch (err) {
      setMsg({ ton: "attention", texte: err instanceof Error ? err.message : "Échec" });
    }
  };
  const copier = async () => {
    await navigator.clipboard.writeText(`${location.origin}/examens/${id}/rapport`);
    setMsg({ ton: "info", texte: "Lien interne copié (valable sur le réseau du centre, session requise)." });
  };

  return (
    <div className="p-6">
      <TitrePage
        titre="Rapport"
        sousTitre={<><Link to={`/examens/${id}`} className="font-mono text-bleu-700 hover:underline">{e.numero}</Link> · <span className="font-mono">{e.patient.pseudonyme}</span></>}
        actions={
          courant && (
            <>
              <Bouton icone={<Copy size={16} />} onClick={copier}>Copier le lien interne</Bouton>
              <Bouton icone={<Send size={16} />} onClick={orthanc}>Envoyer vers Orthanc</Bouton>
              <Bouton icone={<Printer size={16} />} onClick={imprimer}>Imprimer</Bouton>
              <Bouton variante="primaire" icone={<Download size={16} />} onClick={() => telecharger(`/api/examens/${id}/rapport.pdf?version=${courant.version}`, `AfriCXR_${e.numero}_v${courant.version}.pdf`)}>
                Télécharger le PDF
              </Bouton>
            </>
          )
        }
      />
      {msg && <div className="mb-4"><Alerte ton={msg.ton}>{msg.texte}</Alerte></div>}
      {!courant ? (
        <div className="space-y-4">
          <Alerte ton="attention" titre="Rapport non validé">
            Un rapport final n'existe qu'après validation par un médecin ou un radiologue. Cet aperçu n'est pas téléchargeable. <Link to={`/examens/${id}`} className="underline">Retour au poste de lecture</Link>
          </Alerte>
          <ApercuNonValide e={e} />
        </div>
      ) : (
        <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
          <div className="h-[calc(100vh-12rem)] min-h-[600px] overflow-hidden rounded-lg border border-graphite-200 bg-graphite-200">
            {pdf ? <iframe ref={frame} src={pdf} title={`Rapport ${e.numero}`} className="h-full w-full" /> : <Chargement texte="Chargement du PDF…" />}
          </div>
          <div className="space-y-4">
            <Carte titre="Versions">
              <ul className="space-y-2">
                {[...rapports].reverse().map((r) => (
                  <li key={r.id}>
                    <button
                      onClick={() => setVersion(r.version)}
                      className={`w-full rounded-md border px-3 py-2 text-left text-sm ${r.version === courant.version ? "border-nuit-900 bg-graphite-50" : "border-graphite-200 hover:bg-graphite-50"}`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-medium">Version {r.version}</span>
                        <span className={`rounded px-1.5 py-0.5 text-xs ${r.statut === "final" ? "bg-sauge-100 text-sauge-700" : "bg-graphite-100 text-graphite-500"}`}>
                          {r.statut === "final" ? "Final" : "Remplacé"}
                        </span>
                      </div>
                      <div className="text-xs text-graphite-500 tabular">{dateHeure(r.cree_le)}</div>
                    </button>
                  </li>
                ))}
              </ul>
            </Carte>
            <Carte titre="Traçabilité">
              <dl className="space-y-2 text-xs">
                <div><dt className="text-graphite-500">Statut de l'examen</dt><dd><BadgeStatut statut={e.statut} /></dd></div>
                <div><dt className="text-graphite-500">Code de vérification (QR)</dt><dd className="font-mono"><Link to={`/verifier/${courant.code}`} className="text-bleu-700 hover:underline">{courant.code}</Link></dd></div>
                <div><dt className="text-graphite-500">Empreinte SHA-256 du contenu</dt><dd className="font-mono break-all">{courant.empreinte_contenu}</dd></div>
                <div><dt className="text-graphite-500">Empreinte SHA-256 du fichier</dt><dd className="font-mono break-all">{courant.empreinte_fichier}</dd></div>
                <div><dt className="text-graphite-500">Orthanc</dt><dd>{courant.envoye_orthanc ? "Envoyé" : "Non envoyé"}</dd></div>
                <div><dt className="text-graphite-500">Nom du fichier</dt><dd className="font-mono">AfriCXR_{e.numero}_v{courant.version}.pdf</dd></div>
              </dl>
            </Carte>
            <p className="text-xs text-graphite-500">Chaque téléchargement et impression est journalisé.</p>
          </div>
        </div>
      )}
    </div>
  );
}
