import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Alerte, Bouton, Carte, Case, Champ, Erreur, Input, Select, TitrePage } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { LIBELLE_ROLE, dateHeure } from "../lib/format";
import type { Utilisateur } from "../lib/types";

export default function Profil() {
  const { session, majUtilisateur, a } = useAuth();
  const u = session!.utilisateur;
  const [signature, setSignature] = useState(u.signature);
  const [aveugle, setAveugle] = useState(!!u.preferences.lecture_aveugle);
  const [langue, setLangue] = useState(u.preferences.langue ?? "fr");
  const [mdp, setMdp] = useState({ actuel: "", nouveau: "", confirmation: "" });
  const [okMdp, setOkMdp] = useState(false);
  const [totp, setTotp] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const hist = useQuery({ queryKey: ["historique-connexions"], queryFn: () => api.get<{ date: string; action: string; adresse: string | null }[]>("/api/auth/historique-connexions") });

  const save = useMutation({
    mutationFn: () => api.patch<Utilisateur>("/api/auth/profil", { signature, preferences: { lecture_aveugle: aveugle, langue } }),
    onSuccess: majUtilisateur,
  });
  const changer = useMutation({
    mutationFn: () => {
      if (mdp.nouveau !== mdp.confirmation) throw new Error("Les deux mots de passe ne correspondent pas");
      return api.post("/api/auth/mot-de-passe", { actuel: mdp.actuel, nouveau: mdp.nouveau });
    },
    onSuccess: () => {
      setOkMdp(true);
      setMdp({ actuel: "", nouveau: "", confirmation: "" });
      majUtilisateur({ ...u, doit_changer_mdp: false });
    },
  });
  const preparer = useMutation({ mutationFn: () => api.post<{ secret: string; uri: string }>("/api/auth/totp/preparer"), onSuccess: setTotp });
  const activer = useMutation({
    mutationFn: () => api.post("/api/auth/totp/activer", { code }),
    onSuccess: () => {
      setTotp(null);
      majUtilisateur({ ...u, totp_actif: true });
    },
  });
  const desactiver = useMutation({ mutationFn: () => api.post("/api/auth/totp/desactiver"), onSuccess: () => majUtilisateur({ ...u, totp_actif: false }) });

  return (
    <div className="mx-auto max-w-4xl p-6">
      <TitrePage titre="Mon profil" sousTitre={`${u.nom} · ${u.roles.map((r) => LIBELLE_ROLE[r]).join(", ")} · ${session!.etablissement?.nom}`} />
      {u.doit_changer_mdp && <div className="mb-4"><Alerte ton="attention">Votre mot de passe est temporaire : changez-le maintenant.</Alerte></div>}
      <div className="grid gap-5 md:grid-cols-2">
        <Carte titre="Préférences">
          <div className="space-y-3">
            {a("medecin", "radiologue") && (
              <Champ label="Signature affichée sur les rapports">
                <Input value={signature} onChange={(e) => setSignature(e.target.value)} />
              </Champ>
            )}
            {a("radiologue") && (
              <Case label="Mode lecture en aveugle : masquer l'analyse IA jusqu'à ma première impression" checked={aveugle} onChange={(e) => setAveugle(e.target.checked)} />
            )}
            <Champ label="Langue">
              <Select value={langue} onChange={(e) => setLangue(e.target.value)}>
                <option value="fr">Français</option>
                <option value="en" disabled>English (bientôt)</option>
              </Select>
            </Champ>
            {save.error && <Erreur erreur={save.error} />}
            <Bouton variante="primaire" onClick={() => save.mutate()} disabled={save.isPending}>{save.isSuccess ? "Enregistré" : "Enregistrer"}</Bouton>
          </div>
        </Carte>
        <Carte titre="Mot de passe">
          <div className="space-y-3">
            <Champ label="Mot de passe actuel"><Input type="password" autoComplete="current-password" value={mdp.actuel} onChange={(e) => setMdp({ ...mdp, actuel: e.target.value })} /></Champ>
            <Champ label="Nouveau mot de passe" aide="10 caractères minimum, avec une majuscule et un chiffre"><Input type="password" autoComplete="new-password" value={mdp.nouveau} onChange={(e) => setMdp({ ...mdp, nouveau: e.target.value })} /></Champ>
            <Champ label="Confirmation"><Input type="password" autoComplete="new-password" value={mdp.confirmation} onChange={(e) => setMdp({ ...mdp, confirmation: e.target.value })} /></Champ>
            {changer.error && <Erreur erreur={changer.error} />}
            {okMdp && <p className="text-sm text-sauge-700">Mot de passe modifié.</p>}
            <Bouton onClick={() => changer.mutate()} disabled={!mdp.actuel || !mdp.nouveau}>Changer le mot de passe</Bouton>
          </div>
        </Carte>
        <Carte titre="Second facteur (code sur téléphone)">
          {u.totp_actif ? (
            <div className="space-y-3 text-sm">
              <p>Le second facteur est <b>activé</b>.</p>
              <Bouton onClick={() => desactiver.mutate()}>Désactiver</Bouton>
            </div>
          ) : totp ? (
            <div className="space-y-3 text-sm">
              <p>Dans votre application d'authentification (FreeOTP, Aegis, Google Authenticator…), ajoutez un compte avec cette clé :</p>
              <p className="rounded bg-graphite-100 p-2 text-center font-mono tracking-wider break-all">{totp.secret}</p>
              <Champ label="Code à 6 chiffres affiché"><Input inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} className="tabular" /></Champ>
              {activer.error && <Erreur erreur={activer.error} />}
              <Bouton variante="primaire" onClick={() => activer.mutate()} disabled={code.length !== 6}>Activer</Bouton>
            </div>
          ) : (
            <div className="space-y-3 text-sm">
              <p>Protégez votre compte avec un code temporaire généré sur votre téléphone (fonctionne hors ligne).</p>
              <Bouton onClick={() => preparer.mutate()}>Configurer</Bouton>
            </div>
          )}
        </Carte>
        <Carte titre="Historique de mes connexions">
          <ul className="max-h-64 space-y-1 overflow-y-auto text-sm">
            {hist.data?.map((h, i) => (
              <li key={i} className="flex justify-between gap-2">
                <span className="tabular text-graphite-700">{dateHeure(h.date)}</span>
                <span className={h.action === "connexion_echec" ? "text-accent-700" : ""}>{{ connexion: "Connexion", connexion_echec: "Échec", deconnexion: "Déconnexion" }[h.action] ?? h.action}</span>
                <span className="text-xs text-graphite-500">{h.adresse}</span>
              </li>
            ))}
          </ul>
        </Carte>
      </div>
    </div>
  );
}
