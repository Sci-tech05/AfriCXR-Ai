import { useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { getToken } from "./api";
import { useAuth } from "./auth";

export interface Notification {
  id: number;
  texte: string;
  examenId?: number;
  urgent: boolean;
  date: Date;
}

interface RtCtx {
  connecte: boolean;
  notifications: Notification[];
  effacer: () => void;
}

const Ctx = createContext<RtCtx>({ connecte: false, notifications: [], effacer: () => undefined });

/** WebSocket : met à jour la file de travail et prévient quand une analyse est prête ou urgente. */
export function RealtimeProvider({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const qc = useQueryClient();
  const [connecte, setConnecte] = useState(false);
  const [notifications, setNotifications] = useState<Notification[]>([]);

  useEffect(() => {
    if (!session) return;
    let ws: WebSocket | null = null;
    let arret = false;
    let essai: ReturnType<typeof setTimeout>;
    const ouvrir = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/notifications?jeton=${encodeURIComponent(getToken() ?? "")}`);
      ws.onopen = () => setConnecte(true);
      ws.onclose = () => {
        setConnecte(false);
        if (!arret) essai = setTimeout(ouvrir, 3000);
      };
      ws.onmessage = (m) => {
        const ev = JSON.parse(m.data);
        qc.invalidateQueries({ queryKey: ["file"] });
        qc.invalidateQueries({ queryKey: ["ia"] });
        if (ev.type === "examen") {
          qc.invalidateQueries({ queryKey: ["examen", ev.id] });
          if (ev.message && ev.numero) {
            const urgent = ev.priorite === "urgent";
            setNotifications((n) =>
              [
                { id: Date.now() + Math.random(), texte: `${ev.numero} — ${ev.message}`, examenId: ev.id, urgent, date: new Date() },
                ...n,
              ].slice(0, 30),
            );
          }
        }
      };
    };
    ouvrir();
    return () => {
      arret = true;
      clearTimeout(essai);
      ws?.close();
    };
  }, [session, qc]);

  return (
    <Ctx.Provider value={{ connecte, notifications, effacer: () => setNotifications([]) }}>{children}</Ctx.Provider>
  );
}

export const useRealtime = () => useContext(Ctx);
