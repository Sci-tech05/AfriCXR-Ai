import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { Alerte, Bouton, Champ, Input } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import type { Session } from "../lib/types";

type Reponse = Session | { second_facteur: true; jeton_temporaire: string };

export default function Connexion() {
  const { session, ouvrir, messageSortie } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [identifiant, setIdentifiant] = useState("");
  const [mdp, setMdp] = useState("");
  const [code, setCode] = useState("");
  const [temp, setTemp] = useState<string | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [envoi, setEnvoi] = useState(false);
  const [oubli, setOubli] = useState(false);
  const etab = useQuery({ queryKey: ["etab-public"], queryFn: () => api.get<{ nom: string; a_logo: boolean }>("/api/auth/etablissement") });

  if (session) return <Navigate to={(loc.state as { depuis?: string } | null)?.depuis ?? "/"} replace />;

  const soumettre = async (e: FormEvent) => {
    e.preventDefault();
    setErreur(null);
    setEnvoi(true);
    try {
      if (temp) {
        ouvrir(await api.post<Session>("/api/auth/totp", { jeton: temp, code }));
      } else {
        const r = await api.post<Reponse>("/api/auth/connexion", { identifiant, mot_de_passe: mdp });
        if ("second_facteur" in r) setTemp(r.jeton_temporaire);
        else ouvrir(r);
      }
      nav("/", { replace: true });
    } catch (err) {
      setErreur(err instanceof Error ? err.message : "Connexion impossible");
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center bg-nuit-950 p-6">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center gap-3">
          {etab.data?.a_logo ? (
            <img src="/api/admin/etablissement/logo" alt="" className="h-12 w-12 rounded bg-white object-contain p-1" />
          ) : (
            <img src="/favicon.svg" alt="" className="h-12 w-12" />
          )}
          <div>
            <div className="text-lg font-semibold text-white">AfriCXR-AI</div>
            <div className="text-sm text-graphite-400">{etab.data?.nom ?? "Plateforme clinique"}</div>
          </div>
        </div>
        <form onSubmit={soumettre} className="space-y-4 rounded-lg bg-white p-6 shadow-xl">
          <h1 className="text-lg font-semibold text-nuit-900">{temp ? "Vérification en deux étapes" : "Connexion"}</h1>
          {messageSortie && <Alerte ton="info">{messageSortie}</Alerte>}
          {erreur && <Alerte ton="attention">{erreur}</Alerte>}
          {!temp ? (
            <>
              <Champ label="Identifiant (e-mail ou matricule)">
                <Input autoFocus autoComplete="username" value={identifiant} onChange={(e) => setIdentifiant(e.target.value)} required />
              </Champ>
              <Champ label="Mot de passe">
                <Input type="password" autoComplete="current-password" value={mdp} onChange={(e) => setMdp(e.target.value)} required />
              </Champ>
            </>
          ) : (
            <Champ label="Code à 6 chiffres de votre application d'authentification">
              <Input autoFocus inputMode="numeric" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required className="tabular tracking-[0.4em]" />
            </Champ>
          )}
          <Bouton type="submit" variante="primaire" className="w-full" disabled={envoi}>
            {envoi ? "Connexion…" : temp ? "Valider le code" : "Se connecter"}
          </Bouton>
          {!temp && (
            <button type="button" className="text-sm text-bleu-700 hover:underline" onClick={() => setOubli((o) => !o)}>
              Mot de passe oublié ?
            </button>
          )}
          {oubli && (
            <p className="text-sm text-graphite-700">
              Le centre pouvant fonctionner hors ligne, la réinitialisation se fait auprès de l'administrateur de l'établissement, qui vous remettra un mot de passe temporaire.
            </p>
          )}
        </form>
        <p className="mt-4 text-center text-xs text-graphite-400">Outil d'aide à la décision — usage professionnel uniquement.</p>
      </div>
    </div>
  );
}
