import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Ban, Bot, Columns2, EyeOff, FileText, FolderOpen, Play, Square, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import AssistantPanel from "../components/AssistantPanel";
import { Alerte, BadgePriorite, BadgeStatut, Bouton, Case, Chargement, Champ, Erreur, Input, Modale, Select, Textarea } from "../components/ui";
import Viewer, { type Zone } from "../components/Viewer";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { CLASSES, LIBELLE_CLASSE, LIBELLE_CONFIANCE, LIBELLE_PRIORITE, dateHeure, score } from "../lib/format";
import type { Analyse, ExamenDetail } from "../lib/types";

const CONDUITES = [
  "Orienter vers un test de confirmation de la tuberculose",
  "Contrôle radiologique à prévoir",
  "Référence vers un spécialiste",
  "Prise en charge selon le protocole du centre",
  "Pas de conduite particulière liée à la radiographie",
];

function BarresScores({ a }: { a: Analyse }) {
  return (
    <ul className="space-y-2.5">
      {a.resultats.map((r) => {
        const seuil = a.seuils[r.classe]?.valeur ?? null;
        const haut = a.au_dessus.includes(r.classe);
        return (
          <li key={r.classe}>
            <div className="mb-1 flex items-baseline justify-between text-sm">
              <span className={clsx(haut ? "font-semibold text-accent-700" : "text-graphite-700")}>{LIBELLE_CLASSE[r.classe] ?? r.classe}</span>
              <span className={clsx("tabular", haut ? "font-semibold text-accent-700" : "text-graphite-900")}>{score(r.score)}</span>
            </div>
            <div className="relative h-2 rounded-full bg-graphite-100" title={`Seuil local ${score(seuil)}`}>
              <div className={clsx("h-2 rounded-full", haut ? "bg-accent-600" : "bg-graphite-400")} style={{ width: `${r.score * 100}%` }} />
              {seuil !== null && <div className="absolute -top-1 h-4 w-0.5 bg-nuit-900" style={{ left: `${seuil * 100}%` }} />}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function LectureAveugle({ examenId, onFait }: { examenId: number; onFait: () => void }) {
  const [impression, setImpression] = useState("");
  const [classes, setClasses] = useState<string[]>([]);
  const m = useMutation({ mutationFn: () => api.post(`/api/examens/${examenId}/lecture-aveugle`, { impression, classes }), onSuccess: onFait });
  return (
    <div className="space-y-3">
      <Alerte ton="info" titre="Lecture en aveugle">
        L'analyse IA est masquée jusqu'à ce que vous saisissiez votre première impression, pour limiter le biais d'automatisation. Les deux lectures sont conservées.
      </Alerte>
      <Champ label="Votre première impression">
        <Textarea rows={3} value={impression} onChange={(e) => setImpression(e.target.value)} />
      </Champ>
      <div className="grid grid-cols-2 gap-1.5">
        {CLASSES.map((c) => (
          <Case key={c} label={LIBELLE_CLASSE[c]} checked={classes.includes(c)} onChange={(e) => setClasses(e.target.checked ? [...classes, c] : classes.filter((x) => x !== c))} />
        ))}
      </div>
      {m.error && <Erreur erreur={m.error} />}
      <Bouton variante="primaire" className="w-full" disabled={impression.trim().length < 3 || m.isPending} onClick={() => m.mutate()}>
        Enregistrer et afficher l'analyse IA
      </Bouton>
    </div>
  );
}

export default function PosteLecture() {
  const { id } = useParams();
  const examenId = Number(id);
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { a, session } = useAuth();
  const valideur = a("medecin", "radiologue");

  const ex = useQuery({
    queryKey: ["examen", examenId],
    queryFn: () => api.get<ExamenDetail>(`/api/examens/${examenId}`),
    refetchInterval: (q) => (q.state.data && ["recu", "en_analyse"].includes(q.state.data.statut) && q.state.data.analyses.length === 0 ? 2000 : false),
  });
  const comparerId = params.get("comparer");
  const exComp = useQuery({
    queryKey: ["examen", Number(comparerId)],
    queryFn: () => api.get<ExamenDetail>(`/api/examens/${comparerId}`),
    enabled: !!comparerId,
  });

  const [carteOn, setCarteOn] = useState(false);
  const [classeCarte, setClasseCarte] = useState<string>("");
  const [opacite, setOpacite] = useState(0.5);
  const [boitesOn, setBoitesOn] = useState(true);
  const [assistant, setAssistant] = useState(false);

  // Validation
  const [decision, setDecision] = useState<"confirmer" | "modifier" | "rejeter" | null>(null);
  const [conclusion, setConclusion] = useState("");
  const [conduite, setConduite] = useState("");
  const [motifRejet, setMotifRejet] = useState("");
  const [classesRetenues, setClassesRetenues] = useState<string[]>([]);
  const [prioriteCorr, setPrioriteCorr] = useState("");
  const [zones, setZones] = useState<Zone[]>([]);
  const [dessin, setDessin] = useState(false);
  const [revalider, setRevalider] = useState(false);
  const [annuler, setAnnuler] = useState(false);
  const [motifAnnul, setMotifAnnul] = useState("");

  const e = ex.data;
  const analyse = e?.analyses[e.analyses.length - 1];

  useEffect(() => {
    if (!analyse) return;
    const principale = analyse.au_dessus[0] ?? analyse.classes_carte[0] ?? "";
    setClasseCarte((c) => c || principale);
    setClassesRetenues(analyse.au_dessus);
  }, [analyse]);

  const valider = useMutation({
    mutationFn: () =>
      api.post<{ rapport_version: number }>(`/api/examens/${examenId}/validation`, {
        decision,
        conclusion,
        conduite,
        motif_rejet: decision === "rejeter" ? motifRejet : null,
        classes: decision === "modifier" ? classesRetenues : null,
        priorite: decision === "modifier" && prioriteCorr ? prioriteCorr : null,
        zones: decision === "modifier" ? zones : null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["examen", examenId] });
      qc.invalidateQueries({ queryKey: ["file"] });
      setDecision(null);
      setRevalider(false);
      nav(`/examens/${examenId}/rapport`);
    },
  });
  const ia = useQuery({ queryKey: ["ia"], queryFn: () => api.get<{ modele_installe: boolean }>("/api/ia/etat") });
  const lancer = useMutation({
    mutationFn: () => api.post(`/api/examens/${examenId}/analyser`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["examen", examenId] }),
  });
  const annulerM = useMutation({
    mutationFn: () => api.post(`/api/examens/${examenId}/annuler`, { motif: motifAnnul }),
    onSuccess: () => {
      setAnnuler(false);
      qc.invalidateQueries({ queryKey: ["examen", examenId] });
    },
  });

  const carteUrl = useMemo(
    () => (carteOn && analyse && classeCarte && analyse.classes_carte.includes(classeCarte) ? `/api/analyses/${analyse.id}/carte/${classeCarte}` : null),
    [carteOn, analyse, classeCarte],
  );

  if (ex.isLoading) return <Chargement />;
  if (ex.error || !e) return <div className="p-6"><Erreur erreur={ex.error} /></div>;

  const termine = ["valide", "modifie", "rejete"].includes(e.statut);
  const derniereVal = e.validations[e.validations.length - 1];
  const enAttente = ["recu", "en_analyse"].includes(e.statut) && !analyse;
  const lectureHumaineSeule = e.statut === "recu" && !analyse && e.controles.length === 0;
  const peutValider = valideur && !e.masque_aveugle && e.statut !== "annule" && (!termine || revalider) && !(enAttente && !lectureHumaineSeule);
  const confirmable = !!analyse && !analyse.abstention;
  const boites = boitesOn && analyse && !analyse.abstention ? analyse.localisations : [];
  const qcDernier = e.controles[e.controles.length - 1];

  const barreViewer = analyse && !analyse.abstention && analyse.classes_carte.length > 0 && (
    <>
      <label className="flex items-center gap-1.5 text-xs">
        <input type="checkbox" checked={carteOn} onChange={(ev) => setCarteOn(ev.target.checked)} className="accent-bleu-600" /> Carte d'attention
      </label>
      <select value={classeCarte} onChange={(ev) => setClasseCarte(ev.target.value)} className="rounded bg-nuit-800 px-1.5 py-0.5 text-xs text-graphite-200" aria-label="Classe de la carte">
        {analyse.classes_carte.map((c) => (
          <option key={c} value={c}>{LIBELLE_CLASSE[c]}</option>
        ))}
      </select>
      <input type="range" min={0.1} max={1} step={0.05} value={opacite} onChange={(ev) => setOpacite(Number(ev.target.value))} className="w-20 accent-bleu-600" aria-label="Opacité de la carte" disabled={!carteOn} />
      <label className="flex items-center gap-1.5 text-xs">
        <input type="checkbox" checked={boitesOn} onChange={(ev) => setBoitesOn(ev.target.checked)} className="accent-bleu-600" /> Boîtes
      </label>
    </>
  );

  return (
    <div className="flex h-full flex-col">
      {/* Barre patient */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-nuit-800 bg-nuit-900 px-5 py-2.5 text-sm text-graphite-200">
        <span className="font-mono font-semibold text-white">{e.patient.pseudonyme}</span>
        {e.patient.identite && <span className="text-white">{e.patient.identite.nom} {e.patient.identite.prenom}</span>}
        <span>{e.patient.sexe} · {e.patient.age ?? "?"} ans</span>
        <span>Examen <span className="font-mono">{e.numero}</span></span>
        <span className="tabular">{dateHeure(e.date)}</span>
        <span>Appareil : {e.appareil || "—"} · {e.incidence}{e.image_secondaire ? " · image secondaire" : ""}</span>
        <BadgeStatut statut={e.statut} />
        <div className="ml-auto flex items-center gap-2">
          {e.autres_examens.length > 0 && (
            <select
              className="rounded bg-nuit-800 px-2 py-1 text-xs"
              value={comparerId ?? ""}
              onChange={(ev) => setParams(ev.target.value ? { comparer: ev.target.value } : {})}
              aria-label="Comparer avec un examen antérieur"
            >
              <option value="">Comparer avec…</option>
              {e.autres_examens.map((o) => (
                <option key={o.id} value={o.id}>{o.numero} — {dateHeure(o.date)}</option>
              ))}
            </select>
          )}
          <Link to={`/patients/${e.patient.id}`} className="flex items-center gap-1 rounded px-2 py-1 text-xs hover:bg-nuit-800"><FolderOpen size={14} /> Dossier</Link>
          {!e.masque_aveugle && <BadgePriorite priorite={e.priorite} grand />}
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Zone 1 — Visualiseur */}
        <div className={clsx("grid min-w-0 flex-1", comparerId ? "grid-cols-2 gap-px bg-nuit-800" : "grid-cols-1")}>
          {comparerId && exComp.data && (
            <div className="relative min-h-0">
              <Viewer compact imageUrl={`/api/examens/${comparerId}/image`} largeur={exComp.data.largeur ?? 1024} hauteur={exComp.data.hauteur ?? 1024}
                legende={<>Antérieur : {exComp.data.numero} — {dateHeure(exComp.data.date)}</>}
                barre={<button className="rounded p-1 hover:bg-nuit-800" onClick={() => setParams({})} aria-label="Fermer la comparaison"><X size={15} /></button>} />
            </div>
          )}
          <div className="relative min-h-0">
            {e.largeur && e.hauteur ? (
              <Viewer
                imageUrl={`/api/examens/${examenId}/image?v=${e.controles.length}`}
                largeur={e.largeur}
                hauteur={e.hauteur}
                carteUrl={carteUrl}
                opaciteCarte={opacite}
                boites={boites}
                zones={decision === "modifier" ? zones : []}
                zoneActive={dessin}
                onZone={(z) => {
                  setZones((zs) => [...zs, z]);
                  setDessin(false);
                }}
                barre={barreViewer || (comparerId ? <Columns2 size={15} /> : null)}
                legende={comparerId ? <>Actuel : {e.numero}</> : undefined}
              />
            ) : (
              <div className="p-6 text-graphite-300">Pas d'image.</div>
            )}
          </div>
        </div>

        {/* Zone 2 — Analyse IA */}
        <aside className="flex w-[380px] shrink-0 flex-col overflow-y-auto border-l border-graphite-200 bg-white">
          <div className="border-b border-graphite-200 px-4 py-3">
            <h2 className="text-sm font-semibold text-nuit-900">Analyse IA</h2>
            {qcDernier && (
              <p className="mt-0.5 text-xs text-graphite-500">
                Qualité image : <b className="text-graphite-700">{qcDernier.verdict}</b> ({score(qcDernier.score)})
                {qcDernier.defauts.length > 0 && <> · <Link to={`/examens/${examenId}/qualite`} className="text-bleu-700 hover:underline">détails</Link></>}
              </p>
            )}
          </div>
          <div className="flex-1 space-y-4 p-4">
            {e.statut === "annule" && <Alerte ton="attention" titre="Examen annulé">{e.motif_annulation}</Alerte>}
            {e.masque_aveugle ? (
              <LectureAveugle examenId={examenId} onFait={() => qc.invalidateQueries({ queryKey: ["examen", examenId] })} />
            ) : enAttente && !lectureHumaineSeule ? (
              <div className="flex items-center gap-3 text-sm text-graphite-700">
                <span className="h-5 w-5 animate-spin rounded-full border-2 border-graphite-300 border-t-nuit-900" />
                {e.statut === "en_analyse" ? "Analyse en cours…" : "En attente du service d'inférence…"}
              </div>
            ) : !analyse ? (
              <div className="space-y-3 text-sm text-graphite-700">
                {e.statut === "qualite_insuffisante" ? (
                  <Alerte ton="attention" titre="Qualité insuffisante">Aucun score n'est produit. <Link className="text-bleu-700 underline" to={`/examens/${examenId}/qualite`}>Voir le contrôle qualité</Link></Alerte>
                ) : (
                  <>
                    <p>Aucune analyse IA : lecture humaine seule.</p>
                    {ia.data && !ia.data.modele_installe && (
                      <p className="text-xs text-graphite-500">Aucun modèle IA n'est installé sur ce serveur. Le contrôle qualité a été réalisé ; aucun score n'est produit.</p>
                    )}
                    {!termine && e.statut !== "annule" && ia.data?.modele_installe && a("medecin", "radiologue", "personnel") && (
                      <Bouton icone={<Play size={15} />} onClick={() => lancer.mutate()} disabled={lancer.isPending}>Lancer l'analyse IA</Bouton>
                    )}
                  </>
                )}
              </div>
            ) : analyse.abstention ? (
              <Alerte ton="attention" titre="Analyse non concluante — lecture humaine requise">
                L'IA juge son analyse non fiable (incertitude {score(analyse.incertitude)}). Aucun score n'est mis en avant.
              </Alerte>
            ) : (
              <>
                <div className={clsx("rounded-md px-3 py-2 text-sm", analyse.priorite === "standard" ? "bg-graphite-100 text-graphite-700" : "bg-accent-100 text-accent-700")}>
                  <span className="font-semibold">{LIBELLE_PRIORITE[analyse.priorite]}</span> — {analyse.message}
                </div>
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-graphite-500">Scores de suspicion</h3>
                  <BarresScores a={analyse} />
                  <p className="mt-2 text-[11px] text-graphite-500">Trait vertical : seuil local. En couleur : classes au-dessus du seuil.</p>
                </div>
                {analyse.forcee && <Alerte ton="attention">Analyse forcée sur une image de qualité insuffisante : résultats peu fiables.</Alerte>}
              </>
            )}
            {analyse && !e.masque_aveugle && (
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-t border-graphite-100 pt-3 text-xs">
                <dt className="text-graphite-500">Confiance</dt>
                <dd className="font-medium">{analyse.confiance ? LIBELLE_CONFIANCE[analyse.confiance] : "—"} <span className="text-graphite-500 tabular">(incertitude {score(analyse.incertitude)})</span></dd>
                <dt className="text-graphite-500">Seuils</dt>
                <dd className="tabular">
                  TB {score(analyse.seuils.tuberculose?.valeur)} · {[...new Set(Object.values(analyse.seuils).map((s) => s?.version))].filter(Boolean).join(", ")}
                </dd>
                <dt className="text-graphite-500">Modèle</dt>
                <dd>{analyse.modele.nom} v{analyse.modele.version}</dd>
                <dt className="text-graphite-500">Règle de triage</dt>
                <dd>n° {analyse.regle} · {analyse.duree_ms} ms</dd>
              </dl>
            )}
            {e.lecture_aveugle && (
              <div className="rounded-md bg-graphite-50 p-3 text-xs">
                <div className="mb-1 flex items-center gap-1 font-semibold text-graphite-700"><EyeOff size={13} /> Votre lecture en aveugle</div>
                <p>{e.lecture_aveugle.impression}</p>
                {e.lecture_aveugle.classes.length > 0 && <p className="mt-1 text-graphite-500">{e.lecture_aveugle.classes.map((c) => LIBELLE_CLASSE[c]).join(", ")}</p>}
              </div>
            )}
            {!e.masque_aveugle && a("medecin", "radiologue", "personnel", "referent_ia") && (
              <Bouton className="w-full" icone={<Bot size={16} />} onClick={() => setAssistant(true)}>Questionner l'assistant IA</Bouton>
            )}
          </div>
        </aside>

        {assistant && (
          <aside className="flex w-[420px] shrink-0 flex-col border-l border-graphite-200 bg-graphite-50">
            <div className="flex items-center justify-between border-b border-graphite-200 bg-white px-4 py-3">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-nuit-900"><Bot size={16} /> Assistant</h2>
              <button onClick={() => setAssistant(false)} className="rounded p-1 hover:bg-graphite-100" aria-label="Fermer l'assistant"><X size={16} /></button>
            </div>
            <div className="min-h-0 flex-1">
              <AssistantPanel
                examenId={examenId}
                onInserer={
                  valideur && peutValider
                    ? (t) => {
                        setDecision((d) => d ?? (confirmable ? "confirmer" : "modifier"));
                        setConclusion((c) => (c ? c + "\n" + t : t));
                      }
                    : undefined
                }
              />
            </div>
          </aside>
        )}
      </div>

      {/* Zone 3 — Validation professionnelle */}
      <div className="border-t border-graphite-200 bg-white px-5 py-3">
        {termine && derniereVal && !revalider && (
          <div className="flex flex-wrap items-center gap-4 text-sm">
            <span>
              <b>{!analyse ? "Lecture humaine (sans analyse IA)" : derniereVal.decision === "valide" ? "Analyse confirmée" : derniereVal.decision === "modifie" ? "Analyse modifiée" : "Analyse IA rejetée"}</b> par {derniereVal.valideur?.nom} le {dateHeure(derniereVal.cree_le)} (version {derniereVal.version})
            </span>
            <span className="max-w-xl truncate text-graphite-700" title={derniereVal.conclusion}>« {derniereVal.conclusion} »</span>
            <div className="ml-auto flex gap-2">
              {valideur && <Bouton onClick={() => setRevalider(true)}>Modifier la validation</Bouton>}
              <Bouton variante="primaire" icone={<FileText size={16} />} onClick={() => nav(`/examens/${examenId}/rapport`)}>Rapport</Bouton>
            </div>
          </div>
        )}
        {!termine && !valideur && (
          <div className="flex items-center justify-between text-sm text-graphite-700">
            <span>La validation est réservée aux médecins et radiologues.</span>
            <Bouton icone={<FileText size={16} />} onClick={() => nav(`/examens/${examenId}/rapport`)}>Aperçu du rapport</Bouton>
          </div>
        )}
        {peutValider && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-2 text-sm font-semibold text-nuit-900">Validation professionnelle</span>
              <Bouton variante={decision === "confirmer" ? "primaire" : "secondaire"} disabled={!confirmable} onClick={() => setDecision("confirmer")} title={!confirmable ? "Aucune analyse IA exploitable à confirmer" : undefined}>
                Confirmer
              </Bouton>
              <Bouton variante={decision === "modifier" ? "primaire" : "secondaire"} onClick={() => setDecision("modifier")}>
                {analyse ? "Modifier" : "Lecture humaine"}
              </Bouton>
              <Bouton variante={decision === "rejeter" ? "priorite" : "secondaire"} disabled={!analyse} onClick={() => setDecision("rejeter")}>
                Rejeter
              </Bouton>
              <div className="ml-auto flex gap-2">
                {revalider && <Bouton variante="fantome" onClick={() => setRevalider(false)}>Annuler la modification</Bouton>}
                <Bouton variante="fantome" icone={<FileText size={16} />} onClick={() => nav(`/examens/${examenId}/rapport`)}>Aperçu du rapport</Bouton>
                {!termine && <Bouton variante="fantome" icone={<Ban size={16} />} onClick={() => setAnnuler(true)}>Annuler l'examen</Bouton>}
              </div>
            </div>
            {decision && (
              <div className="grid gap-4 lg:grid-cols-[1fr_1fr_auto]">
                <div className="space-y-3">
                  <Champ label="Conclusion du médecin *">
                    <Textarea rows={3} value={conclusion} onChange={(ev) => setConclusion(ev.target.value)} placeholder="Votre conclusion, sous votre responsabilité" />
                  </Champ>
                  {decision === "rejeter" && (
                    <Champ label="Motif du rejet de l'analyse IA *">
                      <Input value={motifRejet} onChange={(ev) => setMotifRejet(ev.target.value)} />
                    </Champ>
                  )}
                </div>
                <div className="space-y-3">
                  <Champ label="Conduite à tenir">
                    <Select value={CONDUITES.includes(conduite) ? conduite : ""} onChange={(ev) => setConduite(ev.target.value)}>
                      <option value="">— Choisir ou saisir ci-dessous —</option>
                      {CONDUITES.map((c) => <option key={c}>{c}</option>)}
                    </Select>
                  </Champ>
                  <Input value={conduite} onChange={(ev) => setConduite(ev.target.value)} placeholder="Précisions" aria-label="Conduite à tenir (texte libre)" />
                  {decision === "modifier" && (
                    <div className="rounded-md border border-graphite-200 p-3">
                      <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-graphite-500">Anomalies retenues</div>
                      <div className="grid grid-cols-2 gap-1.5">
                        {CLASSES.map((c) => (
                          <Case key={c} label={LIBELLE_CLASSE[c]} checked={classesRetenues.includes(c)}
                            onChange={(ev) => setClassesRetenues(ev.target.checked ? [...classesRetenues, c] : classesRetenues.filter((x) => x !== c))} />
                        ))}
                      </div>
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <Select value={prioriteCorr} onChange={(ev) => setPrioriteCorr(ev.target.value)} className="w-44" aria-label="Priorité ajustée">
                          <option value="">Priorité inchangée</option>
                          <option value="urgent">Urgent</option>
                          <option value="prioritaire">Prioritaire</option>
                          <option value="standard">Standard</option>
                        </Select>
                        <Bouton taille="sm" variante={dessin ? "primaire" : "secondaire"} icone={<Square size={14} />} onClick={() => setDessin((d) => !d)}>Dessiner une zone</Bouton>
                        {zones.length > 0 && (
                          <Bouton taille="sm" variante="fantome" icone={<Trash2 size={14} />} onClick={() => setZones([])}>{zones.length} zone(s)</Bouton>
                        )}
                      </div>
                    </div>
                  )}
                </div>
                <div className="flex flex-col justify-end gap-2">
                  <p className="text-xs text-graphite-500">Valideur : <b>{session?.utilisateur.nom}</b></p>
                  {valider.error && <Erreur erreur={valider.error} />}
                  <Bouton
                    variante="primaire"
                    disabled={conclusion.trim().length < 3 || (decision === "rejeter" && motifRejet.trim().length < 3) || valider.isPending}
                    onClick={() => valider.mutate()}
                  >
                    {valider.isPending ? "Génération du rapport…" : "Valider et générer le rapport"}
                  </Bouton>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <Modale
        ouvert={annuler}
        titre="Annuler l'examen"
        onFermer={() => setAnnuler(false)}
        pied={
          <>
            <Bouton onClick={() => setAnnuler(false)}>Retour</Bouton>
            <Bouton variante="primaire" disabled={motifAnnul.trim().length < 5 || annulerM.isPending} onClick={() => annulerM.mutate()}>Annuler l'examen</Bouton>
          </>
        }
      >
        <p className="text-sm text-graphite-700">L'examen n'est pas supprimé : il est marqué « Annulé » et le motif est conservé dans le journal d'audit.</p>
        <Champ label="Motif (obligatoire)"><Textarea rows={3} value={motifAnnul} onChange={(ev) => setMotifAnnul(ev.target.value)} /></Champ>
        {annulerM.error && <Erreur erreur={annulerM.error} />}
      </Modale>
    </div>
  );
}
