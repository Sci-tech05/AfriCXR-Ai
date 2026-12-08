import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, getToken, setToken, setUnauthorizedHandler } from "./api";
import type { Role, Session, Utilisateur } from "./types";

interface AuthCtx {
  session: Session | null;
  chargement: boolean;
  messageSortie: string | null;
  ouvrir: (s: Session) => void;
  fermer: (message?: string) => void;
  majUtilisateur: (u: Utilisateur) => void;
  a: (...roles: Role[]) => boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [chargement, setChargement] = useState(true);
  const [messageSortie, setMessageSortie] = useState<string | null>(null);
  const derniereActivite = useRef(Date.now());
  const dernierRenouvellement = useRef(Date.now());

  const fermer = useCallback((message?: string) => {
    if (getToken()) api.post("/api/auth/deconnexion").catch(() => undefined);
    setToken(null);
    setSession(null);
    setMessageSortie(message ?? null);
  }, []);

  const ouvrir = useCallback((s: Session) => {
    if (s.jeton) setToken(s.jeton);
    derniereActivite.current = Date.now();
    dernierRenouvellement.current = Date.now();
    setMessageSortie(null);
    setSession(s);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setToken(null);
      setSession(null);
      setMessageSortie("Votre session a expiré. Reconnectez-vous.");
    });
    if (!getToken()) {
      setChargement(false);
      return;
    }
    api
      .get<Session>("/api/auth/moi")
      .then((s) => setSession({ ...s, jeton: getToken() }))
      .catch(() => setToken(null))
      .finally(() => setChargement(false));
  }, []);

  // Expiration après inactivité (15 min par défaut, paramétrable côté serveur) ;
  // la session est renouvelée tant que l'utilisateur est actif.
  useEffect(() => {
    if (!session) return;
    const marquer = () => (derniereActivite.current = Date.now());
    const evts = ["mousemove", "keydown", "mousedown", "wheel", "touchstart"];
    evts.forEach((e) => window.addEventListener(e, marquer, { passive: true }));
    const limite = session.expire_minutes * 60_000;
    const t = setInterval(() => {
      const now = Date.now();
      if (now - derniereActivite.current > limite - 5_000) {
        fermer("Session fermée après inactivité. Reconnectez-vous.");
        return;
      }
      if (now - dernierRenouvellement.current > 120_000 && now - derniereActivite.current < 120_000) {
        dernierRenouvellement.current = now;
        api
          .post<{ jeton: string }>("/api/auth/renouveler")
          .then((r) => setToken(r.jeton))
          .catch(() => undefined);
      }
    }, 15_000);
    return () => {
      clearInterval(t);
      evts.forEach((e) => window.removeEventListener(e, marquer));
    };
  }, [session, fermer]);

  const value = useMemo<AuthCtx>(
    () => ({
      session,
      chargement,
      messageSortie,
      ouvrir,
      fermer,
      majUtilisateur: (u) => setSession((s) => (s ? { ...s, utilisateur: u } : s)),
      a: (...roles) => !!session && session.utilisateur.roles.some((r) => roles.includes(r)),
    }),
    [session, chargement, messageSortie, ouvrir, fermer],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("AuthProvider manquant");
  return c;
}
