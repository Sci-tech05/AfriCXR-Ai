import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ImageUp, Search, Smartphone, UserPlus } from "lucide-react";
import { useEffect, useState, type DragEvent, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { Alerte, Bouton, Carte, Case, Champ, Input, Select, TitrePage } from "../components/ui";
import { api, qs } from "../lib/api";
import type { Patient } from "../lib/types";

const ACCEPT = ".dcm,.dicom,image/png,image/jpeg,application/dicom";

export default function NouvelExamen() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [mode, setMode] = useState<"existant" | "nouveau">("existant");
  const [recherche, setRecherche] = useState("");
  const [patient, setPatient] = useState<Patient | null>(null);
  const [np, setNp] = useState({ nom: "", prenom: "", numero_dossier: "", sexe: "F", date_naissance: "", tb: false, vih: "inconnu", contact_tb: false });
  const [fichier, setFichier] = useState<File | null>(null);
  const [apercu, setApercu] = useState<string | null>(null);
  const [survol, setSurvol] = useState(false);
  const [source, setSource] = useState<"manuel" | "photo">("manuel");
  const [ctx, setCtx] = useState({ motif: "", toux_2_semaines: false, fievre: false, perte_poids: false, sueurs: false, vih: "", antecedent_tb: false, contact_tb: false });
  const [incidence, setIncidence] = useState("PA");
  const [position, setPosition] = useState("debout");
  const [appareil, setAppareil] = useState("");
  const [consent, setConsent] = useState(false);
  const [consentRech, setConsentRech] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);

  const res = useQuery({
    queryKey: ["patients", recherche],
    queryFn: () => api.get<Patient[]>(`/api/patients${qs({ q: recherche })}`),
    enabled: mode === "existant",
  });

  useEffect(() => {
    const pid = params.get("patient");
    if (pid && res.data && !patient) {
      const p = res.data.find((x) => String(x.id) === pid);
      if (p) setPatient(p);
    }
  }, [params, res.data, patient]);

  useEffect(() => {
    if (!fichier || !/image\/(png|jpeg)/.test(fichier.type)) {
      setApercu(null);
      return;
    }
    const u = URL.createObjectURL(fichier);
    setApercu(u);
    return () => URL.revokeObjectURL(u);
  }, [fichier]);

  const deposer = (e: DragEvent) => {
    e.preventDefault();
    setSurvol(false);
    const f = e.dataTransfer.files[0];
    if (f) setFichier(f);
  };

  const envoyer = async (lancer: boolean, e?: FormEvent) => {
    e?.preventDefault();
    setErreur(null);
    if (!fichier) return setErreur("Sélectionnez une image (DICOM, PNG ou JPEG).");
    if (mode === "existant" && !patient) return setErreur("Choisissez un patient ou créez-en un.");
    if (mode === "nouveau" && !np.nom.trim()) return setErreur("Le nom du patient est obligatoire.");
    if (!consent) return setErreur("Le consentement du patient doit être recueilli selon le cadre du centre.");
    const fd = new FormData();
    fd.append("image", fichier);
    if (mode === "existant" && patient) fd.append("patient_id", String(patient.id));
    else
      fd.append(
        "nouveau_patient",
        JSON.stringify({
          nom: np.nom, prenom: np.prenom, numero_dossier: np.numero_dossier, sexe: np.sexe,
          date_naissance: np.date_naissance || null,
          antecedents: { tb: np.tb, vih: np.vih, contact_tb: np.contact_tb },
        }),
      );
    const contexte = Object.fromEntries(Object.entries(ctx).filter(([, v]) => v !== "" && v !== false));
    fd.append("contexte", JSON.stringify(contexte));
    fd.append("incidence", incidence);
    fd.append("position", position);
    fd.append("appareil", appareil);
    fd.append("source", source);
    fd.append("consentement", String(consent));
    fd.append("consentement_recherche", String(consentRech));
    fd.append("lancer_analyse", String(lancer));
    setEnvoi(true);
    try {
      const r = await api.post<{ id: number }>("/api/examens", fd);
      // L'utilisateur ne reste jamais devant un écran figé : il suit le contrôle qualité puis la lecture.
      nav(lancer ? `/examens/${r.id}/qualite` : `/examens/${r.id}`);
    } catch (err) {
      setErreur(err instanceof Error ? err.message : "Échec de l'import");
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <form className="p-6" onSubmit={(e) => envoyer(true, e)}>
      <TitrePage titre="Nouvel examen" sousTitre="Faire entrer une radiographie avec le contexte clinique utile au triage" />
      <Alerte ton="info">
        Les examens envoyés par l'appareil de radiologie via Orthanc apparaissent automatiquement dans la file de travail. Utilisez cette page pour un import manuel.
      </Alerte>
      <div className="mt-5 grid gap-5 xl:grid-cols-2">
        <div className="space-y-5">
          <Carte
            titre="1. Patient"
            actions={
              <div className="flex rounded-md border border-graphite-200 p-0.5 text-sm">
                {(["existant", "nouveau"] as const).map((m) => (
                  <button key={m} type="button" onClick={() => setMode(m)} className={clsx("rounded px-3 py-1", mode === m ? "bg-nuit-900 text-white" : "text-graphite-700")}>
                    {m === "existant" ? "Patient existant" : "Nouveau patient"}
                  </button>
                ))}
              </div>
            }
          >
            {mode === "existant" ? (
              patient ? (
                <div className="flex items-center justify-between rounded-md bg-graphite-100 px-4 py-3">
                  <div>
                    <div className="font-medium">{patient.identite?.nom} {patient.identite?.prenom}</div>
                    <div className="text-sm text-graphite-500"><span className="font-mono">{patient.pseudonyme}</span> · {patient.sexe} · {patient.age ?? "?"} ans · dossier {patient.identite?.numero_dossier || "—"}</div>
                  </div>
                  <Bouton type="button" taille="sm" onClick={() => setPatient(null)}>Changer</Bouton>
                </div>
              ) : (
                <>
                  <div className="relative">
                    <Search size={16} className="absolute top-3 left-3 text-graphite-400" />
                    <Input className="pl-9" placeholder="Nom, n° de dossier ou pseudonyme" value={recherche} onChange={(e) => setRecherche(e.target.value)} aria-label="Rechercher un patient" />
                  </div>
                  <ul className="mt-2 max-h-56 overflow-y-auto rounded-md border border-graphite-200">
                    {res.data?.slice(0, 30).map((p) => (
                      <li key={p.id}>
                        <button type="button" onClick={() => setPatient(p)} className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-graphite-50">
                          <span>{p.identite?.nom} {p.identite?.prenom} <span className="text-graphite-500">· {p.identite?.numero_dossier}</span></span>
                          <span className="font-mono text-xs text-graphite-500">{p.pseudonyme}</span>
                        </button>
                      </li>
                    ))}
                    {res.data?.length === 0 && (
                      <li className="px-3 py-4 text-center text-sm text-graphite-500">
                        Aucun patient. <Bouton type="button" variante="lien" icone={<UserPlus size={14} />} onClick={() => setMode("nouveau")}>Créer le patient</Bouton>
                      </li>
                    )}
                  </ul>
                </>
              )
            ) : (
              <div className="grid grid-cols-2 gap-3">
                <Champ label="Nom *"><Input value={np.nom} onChange={(e) => setNp({ ...np, nom: e.target.value })} /></Champ>
                <Champ label="Prénom"><Input value={np.prenom} onChange={(e) => setNp({ ...np, prenom: e.target.value })} /></Champ>
                <Champ label="N° de dossier de l'établissement"><Input value={np.numero_dossier} onChange={(e) => setNp({ ...np, numero_dossier: e.target.value })} /></Champ>
                <Champ label="Date de naissance"><Input type="date" value={np.date_naissance} onChange={(e) => setNp({ ...np, date_naissance: e.target.value })} /></Champ>
                <Champ label="Sexe *">
                  <Select value={np.sexe} onChange={(e) => setNp({ ...np, sexe: e.target.value })}>
                    <option value="F">Féminin</option>
                    <option value="M">Masculin</option>
                  </Select>
                </Champ>
                <Champ label="Statut VIH (si connu)">
                  <Select value={np.vih} onChange={(e) => setNp({ ...np, vih: e.target.value })}>
                    <option value="inconnu">Inconnu / non renseigné</option>
                    <option value="negatif">Négatif</option>
                    <option value="positif">Positif</option>
                  </Select>
                </Champ>
                <Case label="Antécédent de tuberculose" checked={np.tb} onChange={(e) => setNp({ ...np, tb: e.target.checked })} />
                <Case label="Contact avec un cas de TB" checked={np.contact_tb} onChange={(e) => setNp({ ...np, contact_tb: e.target.checked })} />
                <p className="col-span-2 text-xs text-graphite-500">Un pseudonyme AfriCXR (PAT-XXXXXX) sera attribué. L'identité est chiffrée et ne quitte jamais le serveur du centre.</p>
              </div>
            )}
          </Carte>

          <Carte titre="2. Contexte clinique (facultatif mais recommandé)">
            <div className="space-y-3">
              <Champ label="Motif"><Input value={ctx.motif} onChange={(e) => setCtx({ ...ctx, motif: e.target.value })} placeholder="ex. toux persistante, dépistage…" /></Champ>
              <div className="grid grid-cols-2 gap-2">
                <Case label="Toux > 2 semaines" checked={ctx.toux_2_semaines} onChange={(e) => setCtx({ ...ctx, toux_2_semaines: e.target.checked })} />
                <Case label="Fièvre" checked={ctx.fievre} onChange={(e) => setCtx({ ...ctx, fievre: e.target.checked })} />
                <Case label="Perte de poids" checked={ctx.perte_poids} onChange={(e) => setCtx({ ...ctx, perte_poids: e.target.checked })} />
                <Case label="Sueurs nocturnes" checked={ctx.sueurs} onChange={(e) => setCtx({ ...ctx, sueurs: e.target.checked })} />
                <Case label="Antécédent de TB" checked={ctx.antecedent_tb} onChange={(e) => setCtx({ ...ctx, antecedent_tb: e.target.checked })} />
                <Case label="Contact TB" checked={ctx.contact_tb} onChange={(e) => setCtx({ ...ctx, contact_tb: e.target.checked })} />
              </div>
              <div className="grid grid-cols-3 gap-3">
                <Champ label="Statut VIH">
                  <Select value={ctx.vih} onChange={(e) => setCtx({ ...ctx, vih: e.target.value })}>
                    <option value="">Non renseigné</option>
                    <option value="negatif">Négatif</option>
                    <option value="positif">Positif</option>
                  </Select>
                </Champ>
                <Champ label="Incidence">
                  <Select value={incidence} onChange={(e) => setIncidence(e.target.value)}>
                    <option value="PA">Face PA</option>
                    <option value="AP">Face AP</option>
                  </Select>
                </Champ>
                <Champ label="Position">
                  <Select value={position} onChange={(e) => setPosition(e.target.value)}>
                    <option value="debout">Debout</option>
                    <option value="couche">Couché</option>
                  </Select>
                </Champ>
              </div>
              <Champ label="Appareil" aide="Lu automatiquement dans le fichier DICOM s'il est renseigné">
                <Input value={appareil} onChange={(e) => setAppareil(e.target.value)} placeholder="ex. Siemens Ysio" />
              </Champ>
            </div>
          </Carte>
        </div>

        <div className="space-y-5">
          <Carte titre="3. Image">
            <div className="mb-3 flex gap-2">
              <Bouton type="button" taille="sm" variante={source === "manuel" ? "primaire" : "secondaire"} icone={<ImageUp size={15} />} onClick={() => setSource("manuel")}>
                Fichier DICOM / PNG / JPEG
              </Bouton>
              <Bouton type="button" taille="sm" variante={source === "photo" ? "primaire" : "secondaire"} icone={<Smartphone size={15} />} onClick={() => setSource("photo")}>
                Photo d'un film
              </Bouton>
            </div>
            {source === "photo" && (
              <Alerte ton="attention">Image secondaire : qualité plus faible, contrôle qualité renforcé. À n'utiliser qu'en l'absence de fichier numérique.</Alerte>
            )}
            <label
              onDragOver={(e) => {
                e.preventDefault();
                setSurvol(true);
              }}
              onDragLeave={() => setSurvol(false)}
              onDrop={deposer}
              className={clsx(
                "mt-3 flex min-h-64 cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed p-6 text-center",
                survol ? "border-bleu-600 bg-bleu-100/50" : "border-graphite-300 bg-graphite-50",
              )}
            >
              <input type="file" accept={ACCEPT} className="sr-only" capture={source === "photo" ? "environment" : undefined} onChange={(e) => setFichier(e.target.files?.[0] ?? null)} />
              {apercu ? (
                <img src={apercu} alt="Aperçu" className="max-h-72 rounded bg-black object-contain" />
              ) : (
                <ImageUp size={36} className="mb-2 text-graphite-400" />
              )}
              {fichier ? (
                <span className="mt-3 text-sm"><b>{fichier.name}</b> · {(fichier.size / 1024 / 1024).toFixed(1)} Mo</span>
              ) : (
                <span className="text-sm text-graphite-500">Glisser-déposer l'image ici, ou cliquer pour choisir<br />DICOM (.dcm), PNG ou JPEG — 50 Mo maximum</span>
              )}
            </label>
            <p className="mt-2 text-xs text-graphite-500">Les métadonnées nominatives sont retirées avant tout envoi au service d'inférence (pseudonymisation).</p>
          </Carte>

          <Carte titre="4. Consentement">
            <div className="space-y-2">
              <Case label="Le patient a été informé et a consenti à l'examen et à l'aide à la lecture par IA, selon le cadre du centre. *" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <Case label="Consentement séparé pour l'utilisation pseudonymisée de l'image dans le protocole de recherche (facultatif)." checked={consentRech} onChange={(e) => setConsentRech(e.target.checked)} />
            </div>
          </Carte>

          {erreur && <Alerte ton="attention">{erreur}</Alerte>}
          <div className="flex flex-wrap justify-end gap-2">
            <Bouton type="button" disabled={envoi} onClick={() => envoyer(false)}>Enregistrer sans analyse (lecture humaine seule)</Bouton>
            <Bouton type="submit" variante="primaire" disabled={envoi}>{envoi ? "Envoi…" : "Enregistrer et lancer l'analyse"}</Bouton>
          </div>
        </div>
      </div>
    </form>
  );
}
