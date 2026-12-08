import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import {
  Activity,
  BarChart3,
  Bell,
  BookOpen,
  Bot,
  ClipboardList,
  Cpu,
  FilePlus2,
  FlaskConical,
  LogOut,
  ScrollText,
  Settings,
  SlidersHorizontal,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { LIBELLE_ROLE, heure } from "../lib/format";
import { useRealtime } from "../lib/realtime";
import type { Role } from "../lib/types";

interface Lien {
  to: string;
  label: string;
  icone: typeof Activity;
  roles: Role[];
}

const LIENS: Lien[] = [
  { to: "/", label: "File de travail", icone: ClipboardList, roles: ["medecin", "radiologue", "personnel", "admin"] },
  { to: "/patients", label: "Patients", icone: Users, roles: ["medecin", "radiologue", "personnel"] },
  { to: "/examens/nouveau", label: "Nouvel examen", icone: FilePlus2, roles: ["medecin", "radiologue", "personnel"] },
  { to: "/statistiques", label: "Statistiques", icone: BarChart3, roles: ["medecin", "radiologue", "admin", "referent_ia"] },
  { to: "/assistant", label: "Assistant IA", icone: Bot, roles: ["medecin", "radiologue", "personnel", "referent_ia"] },
  { to: "/recherche", label: "Recherche", icone: FlaskConical, roles: ["chercheur", "referent_ia"] },
  { to: "/aide", label: "Aide", icone: BookOpen, roles: ["medecin", "radiologue", "personnel", "admin", "referent_ia", "chercheur"] },
];

const ADMIN: Lien[] = [
  { to: "/admin", label: "Établissement", icone: Settings, roles: ["admin"] },
  { to: "/admin?seuils", label: "Seuils locaux", icone: SlidersHorizontal, roles: ["medecin", "radiologue", "referent_ia"] },
  { to: "/admin/modeles", label: "Modèles IA", icone: Cpu, roles: ["referent_ia", "admin"] },
  { to: "/admin/audit", label: "Journal d'audit", icone: ScrollText, roles: ["admin", "referent_ia"] },
];

function Voyant() {
  const { data } = useQuery({
    queryKey: ["ia"],
    queryFn: () => api.get<{ etat: "disponible" | "occupe" | "hors_service"; file: number; modele_installe: boolean }>("/api/ia/etat"),
    refetchInterval: 10_000,
  });
  const brut = data?.etat ?? "hors_service";
  const etat = brut !== "hors_service" && data && !data.modele_installe ? "occupe" : brut;
  const libelle =
    brut !== "hors_service" && data && !data.modele_installe
      ? "Aucun modèle IA installé — lecture humaine"
      : { disponible: "Service IA disponible", occupe: "Service IA occupé", hors_service: "Service IA hors service" }[brut];
  return (
    <div className="flex items-center gap-2 rounded-md bg-nuit-800 px-3 py-1.5 text-xs text-graphite-200" title={libelle}>
      <span
        className={clsx(
          "h-2.5 w-2.5 rounded-full",
          etat === "disponible" && "bg-sauge-100 ring-2 ring-sauge-700",
          etat === "occupe" && "bg-ambre-100 ring-2 ring-ambre-700",
          etat === "hors_service" && "bg-accent-600",
        )}
      />
      <span>{libelle}</span>
      {data && data.file > 0 && <span className="tabular rounded bg-nuit-700 px-1.5">{data.file} en file</span>}
    </div>
  );
}

function Notifications() {
  const { notifications, effacer, connecte } = useRealtime();
  const [ouvert, setOuvert] = useState(false);
  const nav = useNavigate();
  const urgentes = notifications.filter((n) => n.urgent).length;
  return (
    <div className="relative">
      <button
        onClick={() => setOuvert((o) => !o)}
        className="relative rounded-md p-2 text-graphite-200 hover:bg-nuit-800"
        aria-label={`Notifications (${notifications.length})`}
        title={connecte ? "Temps réel connecté" : "Temps réel déconnecté"}
      >
        <Bell size={18} />
        {notifications.length > 0 && (
          <span className={clsx("absolute -top-0.5 -right-0.5 min-w-4 rounded-full px-1 text-[10px] font-bold tabular", urgentes ? "bg-accent-600 text-white" : "bg-graphite-200 text-nuit-900")}>
            {notifications.length}
          </span>
        )}
      </button>
      {ouvert && (
        <div className="absolute right-0 z-40 mt-2 w-96 rounded-lg border border-graphite-200 bg-white text-graphite-900 shadow-lg">
          <div className="flex items-center justify-between border-b border-graphite-200 px-4 py-2">
            <span className="text-sm font-semibold">Notifications</span>
            <button className="text-xs text-bleu-700 hover:underline" onClick={effacer}>
              Tout effacer
            </button>
          </div>
          <ul className="max-h-96 overflow-y-auto">
            {notifications.length === 0 && <li className="px-4 py-6 text-center text-sm text-graphite-500">Aucune notification</li>}
            {notifications.map((n) => (
              <li key={n.id}>
                <button
                  className="flex w-full gap-3 border-b border-graphite-100 px-4 py-2.5 text-left text-sm hover:bg-graphite-50"
                  onClick={() => {
                    setOuvert(false);
                    if (n.examenId) nav(`/examens/${n.examenId}`);
                  }}
                >
                  <span className={clsx("mt-1.5 h-2 w-2 shrink-0 rounded-full", n.urgent ? "bg-accent-600" : "bg-nuit-600")} />
                  <span className="flex-1">{n.texte}</span>
                  <span className="text-xs text-graphite-500 tabular">{heure(n.date.toISOString())}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function NavItem({ l }: { l: Lien }) {
  const Icone = l.icone;
  return (
    <NavLink
      to={l.to}
      end={l.to === "/" || l.to === "/admin"}
      className={({ isActive }) =>
        clsx(
          "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
          isActive ? "bg-nuit-700 text-white" : "text-graphite-300 hover:bg-nuit-800 hover:text-white",
        )
      }
    >
      <Icone size={17} strokeWidth={1.8} />
      {l.label}
    </NavLink>
  );
}

export default function Layout() {
  const { session, fermer, a } = useAuth();
  if (!session) return null;
  const u = session.utilisateur;
  const admins = ADMIN.filter((l) => a(...l.roles));
  return (
    <div className="flex h-full">
      <aside className="flex w-60 shrink-0 flex-col bg-nuit-900">
        <Link to="/" className="flex items-center gap-2.5 px-5 py-4">
          <img src="/favicon.svg" alt="" className="h-8 w-8" />
          <div>
            <div className="text-[15px] font-semibold leading-tight text-white">AfriCXR-AI</div>
            <div className="text-[11px] leading-tight text-graphite-400">Aide à la lecture thoracique</div>
          </div>
        </Link>
        <nav className="flex-1 space-y-0.5 px-3 py-2" aria-label="Navigation principale">
          {LIENS.filter((l) => a(...l.roles)).map((l) => (
            <NavItem key={l.to} l={l} />
          ))}
          {admins.length > 0 && (
            <>
              <div className="px-3 pt-5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-graphite-500">Administration</div>
              {admins.map((l) => (
                <NavItem key={l.to} l={l} />
              ))}
            </>
          )}
        </nav>
        <p className="px-5 py-4 text-[11px] leading-snug text-graphite-500">
          Outil d'aide à la décision — usage professionnel uniquement. Ne constitue pas un diagnostic.
        </p>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-4 bg-nuit-950 px-5 text-sm text-graphite-200">
          <span className="truncate font-medium text-white">{session.etablissement?.nom}</span>
          <div className="ml-auto flex items-center gap-3">
            <Voyant />
            <Notifications />
            <Link to="/profil" className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-nuit-800">
              <span className="flex h-7 w-7 items-center justify-center rounded-full bg-nuit-700 text-xs font-semibold text-white">
                {u.nom.replace(/^Dr\.? /, "").split(" ").map((p) => p[0]).slice(0, 2).join("")}
              </span>
              <span className="hidden text-left leading-tight lg:block">
                <span className="block text-white">{u.nom}</span>
                <span className="block text-[11px] text-graphite-400">{u.roles.map((r) => LIBELLE_ROLE[r]).join(", ")}</span>
              </span>
            </Link>
            <button onClick={() => fermer()} className="rounded-md p-2 hover:bg-nuit-800" title="Se déconnecter" aria-label="Se déconnecter">
              <LogOut size={17} />
            </button>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
