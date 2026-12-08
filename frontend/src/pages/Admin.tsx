import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Plus, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alerte, Bouton, Carte, Case, Champ, Chargement, Erreur, Input, Modale, Select, Tableau, Textarea, TitrePage, td, th } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { CLASSES, LIBELLE_CLASSE, LIBELLE_ROLE, dateHeure, score } from "../lib/format";
import type { Role, Utilisateur } from "../lib/types";

const ONGLETS = ["Utilisateurs", "Établissement", "Seuils locaux", "Paramètres et sauvegardes"] as const;
const ROLES: Role[] = ["medecin", "radiologue", "personnel", "admin", "referent_ia", "chercheur"];

function Utilisateurs() {
  const qc = useQueryClient();
  const u = useQuery({ queryKey: ["users"], queryFn: () => api.get<Utilisateur[]>("/api/admin/utilisateurs") });
  const [nouveau, setNouveau] = useState(false);
  const [f, setF] = useState({ identifiant: "", nom: "", fonction: "", roles: [] as Role[], mot_de_passe: "" });
  const [temp, setTemp] = useState<string | null>(null);
  const creer = useMutation({
    mutationFn: () => api.post("/api/admin/utilisateurs", f),
    onSuccess: () => {
      setNouveau(false);
      setF({ identifiant: "", nom: "", fonction: "", roles: [], mot_de_passe: "" });
      qc.invalidateQueries({ queryKey: ["users"] });
    },
  });
  const maj = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<Utilisateur> }) => api.patch(`/api/admin/utilisateurs/${id}`, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }),
  });
  const reinit = useMutation({
    mutationFn: (id: number) => api.post<{ mot_de_passe_temporaire: string }>(`/api/admin/utilisateurs/${id}/reinitialiser`),
    onSuccess: (r) => {
      setTemp(r.mot_de_passe_temporaire);
      qc.invalidateQueries({ queryKey: ["users"] });
    },
  });
  if (u.isLoading) return <Chargement />;
  return (
    <Carte titre="Comptes" actions={<Bouton taille="sm" variante="primaire" icone={<Plus size={15} />} onClick={() => setNouveau(true)}>Nouvel utilisateur</Bouton>}>
      {(maj.error || reinit.error) && <div className="mb-3"><Erreur erreur={maj.error || reinit.error} /></div>}
      <div className="-mx-4 -mb-4">
        <Tableau>
          <thead><tr><th className={th}>Nom</th><th className={th}>Identifiant</th><th className={th}>Rôles</th><th className={th}>État</th><th className={th}></th></tr></thead>
          <tbody>
            {u.data?.map((x) => (
              <tr key={x.id}>
                <td className={td}><div className="font-medium">{x.nom}</div><div className="text-xs text-graphite-500">{x.fonction}</div></td>
                <td className={td}>{x.identifiant}</td>
                <td className={td}>{x.roles.map((r) => LIBELLE_ROLE[r]).join(", ")}</td>
                <td className={td}>
                  <span className={clsx("rounded px-1.5 py-0.5 text-xs", x.actif ? "bg-sauge-100 text-sauge-700" : "bg-graphite-100 text-graphite-500")}>{x.actif ? "Actif" : "Désactivé"}</span>
                  {x.verrouille && <span className="ml-1 rounded bg-ambre-100 px-1.5 py-0.5 text-xs text-ambre-700">Verrouillé</span>}
                  {x.totp_actif && <span className="ml-1 rounded bg-bleu-100 px-1.5 py-0.5 text-xs text-bleu-700">2FA</span>}
                </td>
                <td className={`${td} text-right whitespace-nowrap`}>
                  <Bouton taille="sm" variante="fantome" onClick={() => reinit.mutate(x.id)}>Réinitialiser le mot de passe</Bouton>
                  <Bouton taille="sm" variante="fantome" onClick={() => maj.mutate({ id: x.id, body: { actif: !x.actif } })}>{x.actif ? "Désactiver" : "Réactiver"}</Bouton>
                </td>
              </tr>
            ))}
          </tbody>
        </Tableau>
      </div>
      <Modale ouvert={!!temp} titre="Mot de passe temporaire" onFermer={() => setTemp(null)} pied={<Bouton variante="primaire" onClick={() => setTemp(null)}>J'ai transmis le mot de passe</Bouton>}>
        <p className="text-sm">Remettez ce mot de passe à l'utilisateur en main propre. Il devra le changer à sa prochaine connexion.</p>
        <p className="rounded bg-graphite-100 p-3 text-center font-mono text-lg">{temp}</p>
      </Modale>
      <Modale
        ouvert={nouveau}
        titre="Nouvel utilisateur"
        onFermer={() => setNouveau(false)}
        pied={<><Bouton onClick={() => setNouveau(false)}>Annuler</Bouton><Bouton variante="primaire" disabled={creer.isPending} onClick={() => creer.mutate()}>Créer</Bouton></>}
      >
        <Champ label="Identifiant (e-mail ou matricule)"><Input value={f.identifiant} onChange={(e) => setF({ ...f, identifiant: e.target.value })} /></Champ>
        <Champ label="Nom complet"><Input value={f.nom} onChange={(e) => setF({ ...f, nom: e.target.value })} /></Champ>
        <Champ label="Fonction"><Input value={f.fonction} onChange={(e) => setF({ ...f, fonction: e.target.value })} /></Champ>
        <div>
          <span className="mb-1 block text-sm font-medium text-graphite-700">Rôles</span>
          <div className="grid grid-cols-2 gap-1.5">
            {ROLES.map((r) => (
              <Case key={r} label={LIBELLE_ROLE[r]} checked={f.roles.includes(r)} onChange={(e) => setF({ ...f, roles: e.target.checked ? [...f.roles, r] : f.roles.filter((x) => x !== r) })} />
            ))}
          </div>
        </div>
        <Champ label="Mot de passe initial" aide="10 caractères minimum, avec une majuscule et un chiffre. À changer à la première connexion.">
          <Input type="password" value={f.mot_de_passe} onChange={(e) => setF({ ...f, mot_de_passe: e.target.value })} />
        </Champ>
        {creer.error && <Erreur erreur={creer.error} />}
      </Modale>
    </Carte>
  );
}

interface Etab {
  nom: string;
  adresse: string;
  agrement: string;
  entete_rapport: string;
  pied_rapport: string;
  a_logo: boolean;
  parametres: Record<string, string | number>;
  recherche_active: boolean;
  avis_ethique_ref: string | null;
  session_minutes: number;
  max_upload_mb: number;
}

function Etablissement() {
  const qc = useQueryClient();
  const e = useQuery({ queryKey: ["etab"], queryFn: () => api.get<Etab>("/api/admin/etablissement") });
  const [f, setF] = useState<Partial<Etab>>({});
  const [ok, setOk] = useState(false);
  useEffect(() => {
    if (e.data) setF(e.data);
  }, [e.data]);
  const save = useMutation({
    mutationFn: () => api.patch("/api/admin/etablissement", { nom: f.nom, adresse: f.adresse, agrement: f.agrement, entete_rapport: f.entete_rapport, pied_rapport: f.pied_rapport }),
    onSuccess: () => {
      setOk(true);
      qc.invalidateQueries({ queryKey: ["etab"] });
    },
  });
  const logo = async (file?: File) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("fichier", file);
    await api.post("/api/admin/etablissement/logo", fd);
    qc.invalidateQueries({ queryKey: ["etab"] });
  };
  if (!e.data) return <Chargement />;
  return (
    <Carte titre="Établissement et en-tête des rapports">
      <div className="grid gap-4 md:grid-cols-2">
        <Champ label="Nom"><Input value={f.nom ?? ""} onChange={(x) => setF({ ...f, nom: x.target.value })} /></Champ>
        <Champ label="Numéro d'agrément"><Input value={f.agrement ?? ""} onChange={(x) => setF({ ...f, agrement: x.target.value })} /></Champ>
        <Champ label="Adresse" className="md:col-span-2"><Input value={f.adresse ?? ""} onChange={(x) => setF({ ...f, adresse: x.target.value })} /></Champ>
        <Champ label="En-tête des rapports"><Textarea rows={2} value={f.entete_rapport ?? ""} onChange={(x) => setF({ ...f, entete_rapport: x.target.value })} /></Champ>
        <Champ label="Pied des rapports"><Textarea rows={2} value={f.pied_rapport ?? ""} onChange={(x) => setF({ ...f, pied_rapport: x.target.value })} /></Champ>
        <div className="flex items-center gap-3">
          {e.data.a_logo && <img src={`/api/admin/etablissement/logo?${Date.now()}`} alt="Logo" className="h-14 w-14 rounded border border-graphite-200 object-contain" />}
          <label className="cursor-pointer text-sm text-bleu-700 hover:underline">
            {e.data.a_logo ? "Changer le logo" : "Ajouter un logo"}
            <input type="file" accept="image/png,image/jpeg" className="sr-only" onChange={(x) => logo(x.target.files?.[0])} />
          </label>
        </div>
      </div>
      <div className="mt-4 flex items-center justify-end gap-3">
        {ok && <span className="text-sm text-sauge-700">Enregistré.</span>}
        {save.error && <Erreur erreur={save.error} />}
        <Bouton variante="primaire" onClick={() => save.mutate()} disabled={save.isPending}>Enregistrer</Bouton>
      </div>
    </Carte>
  );
}

interface SeuilRow {
  id: number;
  classe: string;
  valeur: number;
  version: string;
  objectif: string;
  sensibilite_cible: number | null;
  specificite_cible: number | null;
  justification: string;
  statut: "propose" | "valide_medical" | "actif" | "archive";
  auteur: string | null;
  validateur: string | null;
  activateur: string | null;
  cree_le: string;
  active_le: string | null;
}

const STATUT_SEUIL = { propose: "Proposé", valide_medical: "Validé médicalement", actif: "Actif", archive: "Archivé" };

function Seuils() {
  const qc = useQueryClient();
  const { a } = useAuth();
  const [classe, setClasse] = useState<string>("tuberculose");
  const [prop, setProp] = useState(false);
  const [f, setF] = useState({ valeur: 0.6, objectif: "triage", sensibilite_cible: 0.9, specificite_cible: 0.7, justification: "" });
  const s = useQuery({ queryKey: ["seuils"], queryFn: () => api.get<{ seuils: SeuilRow[] }>("/api/admin/seuils") });
  const courbe = useQuery({
    queryKey: ["courbe", classe],
    queryFn: () => api.get<{ n: number; positifs: number; negatifs: number; courbe: { seuil: number; sensibilite: number | null; specificite: number | null }[] }>(`/api/admin/seuils/courbe/${classe}`),
  });
  const inv = () => qc.invalidateQueries({ queryKey: ["seuils"] });
  const proposer = useMutation({ mutationFn: () => api.post("/api/admin/seuils", { classe, ...f }), onSuccess: () => { setProp(false); inv(); } });
  const action = useMutation({ mutationFn: (url: string) => api.post(url), onSuccess: inv });
  const lignes = s.data?.seuils.filter((x) => x.classe === classe) ?? [];
  const actif = lignes.find((x) => x.statut === "actif");

  return (
    <div className="space-y-5">
      <Alerte ton="info">
        Calibration locale (recommandation OMS) : un seuil est <b>proposé</b>, puis <b>validé par un médecin référent</b> (autre que l'auteur), puis <b>activé</b> par l'administrateur. Chaque analyse mémorise la version du seuil utilisé.
      </Alerte>
      <div className="flex flex-wrap gap-2">
        {CLASSES.map((c) => {
          const act = s.data?.seuils.find((x) => x.classe === c && x.statut === "actif");
          return (
            <button key={c} onClick={() => setClasse(c)} className={clsx("rounded-md border px-3 py-2 text-left text-sm", classe === c ? "border-nuit-900 bg-white ring-1 ring-nuit-900" : "border-graphite-200 bg-white hover:bg-graphite-50")}>
              <div className="font-medium">{LIBELLE_CLASSE[c]}</div>
              <div className="text-xs text-graphite-500 tabular">{act ? `${score(act.valeur)} · ${act.version}` : "défaut 0,50"}</div>
            </button>
          );
        })}
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        <Carte titre={`Sensibilité / spécificité selon le seuil — ${LIBELLE_CLASSE[classe]}`}>
          {courbe.data && courbe.data.n > 0 ? (
            <>
              <div className="h-56">
                <ResponsiveContainer>
                  <LineChart data={courbe.data.courbe} margin={{ left: -20, right: 8, top: 8 }}>
                    <CartesianGrid vertical={false} stroke="#eef1f5" />
                    <XAxis dataKey="seuil" tick={{ fontSize: 11 }} tickFormatter={(v: number) => v.toFixed(2).replace(".", ",")} />
                    <YAxis domain={[0, 1]} tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(v) => (v === null ? "—" : Number(v).toFixed(2).replace(".", ","))} labelFormatter={(l) => `Seuil ${Number(l).toFixed(2).replace(".", ",")}`} />
                    {actif && <ReferenceLine x={Math.round(actif.valeur * 20) / 20} stroke="#c2410c" strokeDasharray="4 3" />}
                    <Line dataKey="sensibilite" name="Sensibilité" stroke="#172338" strokeWidth={2} dot={false} connectNulls />
                    <Line dataKey="specificite" name="Spécificité" stroke="#2a62c4" strokeWidth={2} dot={false} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-xs text-graphite-500">
                Données locales : {courbe.data.n} lectures validées ({courbe.data.positifs} positives, {courbe.data.negatifs} négatives selon le professionnel). Indicatif : la calibration officielle repose sur le protocole de validation locale. Trait pointillé : seuil actif.
              </p>
            </>
          ) : (
            <p className="text-sm text-graphite-500">Pas encore assez de lectures validées pour tracer la courbe de cette classe.</p>
          )}
        </Carte>
        <Carte titre="Historique des seuils" actions={a("admin", "radiologue", "referent_ia") && <Bouton taille="sm" variante="primaire" icone={<Plus size={15} />} onClick={() => setProp(true)}>Proposer un seuil</Bouton>}>
          {action.error && <div className="mb-3"><Erreur erreur={action.error} /></div>}
          <ul className="space-y-2">
            {lignes.map((x) => (
              <li key={x.id} className="rounded-md border border-graphite-200 p-3 text-sm">
                <div className="flex items-center justify-between">
                  <span className="font-medium tabular">{x.version} · {score(x.valeur)}</span>
                  <span className={clsx("rounded px-1.5 py-0.5 text-xs", x.statut === "actif" ? "bg-sauge-100 text-sauge-700" : x.statut === "archive" ? "bg-graphite-100 text-graphite-500" : "bg-ambre-100 text-ambre-700")}>{STATUT_SEUIL[x.statut]}</span>
                </div>
                <div className="mt-1 text-xs text-graphite-500">
                  Objectif : {x.objectif === "depistage_actif" ? "dépistage actif (haute sensibilité)" : "triage"}
                  {x.sensibilite_cible !== null && ` · Se cible ${score(x.sensibilite_cible)}`}{x.specificite_cible !== null && ` · Sp cible ${score(x.specificite_cible)}`}
                </div>
                <div className="text-xs text-graphite-500">Proposé par {x.auteur ?? "—"} · validé par {x.validateur ?? "—"} · activé par {x.activateur ?? "—"} {x.active_le && `le ${dateHeure(x.active_le)}`}</div>
                {x.justification && <div className="mt-1 text-xs italic text-graphite-700">{x.justification}</div>}
                <div className="mt-2 flex gap-2">
                  {x.statut === "propose" && a("medecin", "radiologue") && <Bouton taille="sm" onClick={() => action.mutate(`/api/admin/seuils/${x.id}/valider-medical`)}>Valider médicalement</Bouton>}
                  {x.statut === "valide_medical" && a("admin") && <Bouton taille="sm" variante="primaire" onClick={() => action.mutate(`/api/admin/seuils/${x.id}/activer`)}>Activer</Bouton>}
                </div>
              </li>
            ))}
          </ul>
          {a("admin") && lignes.filter((x) => x.statut === "archive" && x.active_le).length > 0 && (
            <Bouton taille="sm" variante="fantome" className="mt-3" icone={<RotateCcw size={14} />} onClick={() => action.mutate(`/api/admin/seuils/${classe}/revenir`)}>Revenir au seuil précédent</Bouton>
          )}
        </Carte>
      </div>
      <Modale
        ouvert={prop}
        titre={`Proposer un seuil — ${LIBELLE_CLASSE[classe]}`}
        onFermer={() => setProp(false)}
        pied={<><Bouton onClick={() => setProp(false)}>Annuler</Bouton><Bouton variante="primaire" onClick={() => proposer.mutate()} disabled={proposer.isPending}>Proposer</Bouton></>}
      >
        <Champ label="Objectif du dépistage">
          <Select value={f.objectif} onChange={(e) => setF({ ...f, objectif: e.target.value })}>
            <option value="depistage_actif">Dépistage actif (haute sensibilité)</option>
            <option value="triage">Triage</option>
          </Select>
        </Champ>
        <div className="grid grid-cols-3 gap-3">
          <Champ label="Seuil"><Input type="number" step={0.01} min={0.01} max={0.99} value={f.valeur} onChange={(e) => setF({ ...f, valeur: Number(e.target.value) })} /></Champ>
          <Champ label="Sensibilité cible"><Input type="number" step={0.01} min={0} max={1} value={f.sensibilite_cible} onChange={(e) => setF({ ...f, sensibilite_cible: Number(e.target.value) })} /></Champ>
          <Champ label="Spécificité cible"><Input type="number" step={0.01} min={0} max={1} value={f.specificite_cible} onChange={(e) => setF({ ...f, specificite_cible: Number(e.target.value) })} /></Champ>
        </div>
        <Champ label="Justification (données locales de validation)"><Textarea rows={3} value={f.justification} onChange={(e) => setF({ ...f, justification: e.target.value })} /></Champ>
        {proposer.error && <Erreur erreur={proposer.error} />}
      </Modale>
    </div>
  );
}

function Parametres() {
  const qc = useQueryClient();
  const e = useQuery({ queryKey: ["etab"], queryFn: () => api.get<Etab>("/api/admin/etablissement") });
  const [avis, setAvis] = useState("");
  const [res, setRes] = useState<string | null>(null);
  const sauver = useMutation({ mutationFn: () => api.post<{ dossier: string }>("/api/admin/sauvegardes/lancer"), onSuccess: (r) => { setRes(r.dossier); qc.invalidateQueries({ queryKey: ["etab"] }); } });
  const rech = useMutation({ mutationFn: (active: boolean) => api.post("/api/admin/recherche", { active, avis_ethique_ref: avis }), onSuccess: () => qc.invalidateQueries({ queryKey: ["etab"] }) });
  if (!e.data) return <Chargement />;
  const p = e.data.parametres;
  return (
    <div className="grid gap-5 xl:grid-cols-2">
      <Carte titre="Paramètres">
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
          <dt className="text-graphite-500">Expiration de session (inactivité)</dt><dd className="tabular">{e.data.session_minutes} min</dd>
          <dt className="text-graphite-500">Taille maximale d'import</dt><dd className="tabular">{e.data.max_upload_mb} Mo</dd>
          <dt className="text-graphite-500">Conservation des données</dt><dd>{p.conservation_annees ?? "—"} ans</dd>
          <dt className="text-graphite-500">Planification des sauvegardes</dt><dd>{p.sauvegarde_planification ?? "—"}</dd>
        </dl>
        <p className="mt-3 text-xs text-graphite-500">La durée de session et la taille d'import se règlent dans la configuration du serveur Edge (variables AFRICXR_SESSION_MINUTES, AFRICXR_MAX_UPLOAD_MB).</p>
      </Carte>
      <Carte titre="Sauvegardes">
        <p className="text-sm text-graphite-700">Dernière sauvegarde : <b>{p.derniere_sauvegarde ? dateHeure(String(p.derniere_sauvegarde)) : "jamais"}</b></p>
        <p className="mt-1 text-xs text-graphite-500">Base, images et rapports. Sur le serveur Edge, copier ensuite vers le support externe chiffré et documenter le test de restauration.</p>
        <Bouton className="mt-3" onClick={() => sauver.mutate()} disabled={sauver.isPending}>{sauver.isPending ? "Sauvegarde…" : "Lancer une sauvegarde maintenant"}</Bouton>
        {res && <p className="mt-2 text-xs text-sauge-700">Sauvegarde créée : {res}</p>}
        {sauver.error && <Erreur erreur={sauver.error} />}
      </Carte>
      <Carte titre="Module recherche et annotation (V2)">
        <p className="text-sm text-graphite-700">État : <b>{e.data.recherche_active ? `activé (avis ${e.data.avis_ethique_ref})` : "désactivé"}</b></p>
        {!e.data.recherche_active ? (
          <div className="mt-3 flex gap-2">
            <Input placeholder="Référence de l'avis du comité d'éthique" value={avis} onChange={(x) => setAvis(x.target.value)} />
            <Bouton onClick={() => rech.mutate(true)} disabled={!avis.trim()}>Activer</Bouton>
          </div>
        ) : (
          <Bouton className="mt-3" onClick={() => rech.mutate(false)}>Désactiver</Bouton>
        )}
        {rech.error && <Erreur erreur={rech.error} />}
      </Carte>
    </div>
  );
}

export default function Admin() {
  const { a } = useAuth();
  const admin = a("admin");
  const onglets = admin ? ONGLETS : (["Seuils locaux"] as const);
  const [onglet, setOnglet] = useState<(typeof ONGLETS)[number]>(admin ? "Utilisateurs" : "Seuils locaux");
  return (
    <div className="p-6">
      <TitrePage titre={admin ? "Administration de l'établissement" : "Seuils locaux"} />
      <div className="mb-5 flex gap-1 border-b border-graphite-200">
        {onglets.map((o) => (
          <button key={o} onClick={() => setOnglet(o)} className={clsx("-mb-px border-b-2 px-4 py-2 text-sm", onglet === o ? "border-nuit-900 font-medium text-nuit-900" : "border-transparent text-graphite-500 hover:text-graphite-900")}>
            {o}
          </button>
        ))}
      </div>
      {onglet === "Utilisateurs" && <Utilisateurs />}
      {onglet === "Établissement" && <Etablissement />}
      {onglet === "Seuils locaux" && <Seuils />}
      {onglet === "Paramètres et sauvegardes" && <Parametres />}
    </div>
  );
}
