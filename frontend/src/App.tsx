import type { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router";
import Layout from "./components/Layout";
import { Chargement } from "./components/ui";
import { useAuth } from "./lib/auth";
import type { Role } from "./lib/types";
import Admin from "./pages/Admin";
import Aide from "./pages/Aide";
import AssistantPage from "./pages/AssistantPage";
import Audit from "./pages/Audit";
import Connexion from "./pages/Connexion";
import ControleQualite from "./pages/ControleQualite";
import DossierPatient from "./pages/DossierPatient";
import FileDeTravail from "./pages/FileDeTravail";
import Modeles from "./pages/Modeles";
import NouvelExamen from "./pages/NouvelExamen";
import Patients from "./pages/Patients";
import PosteLecture from "./pages/PosteLecture";
import Profil from "./pages/Profil";
import RapportPage from "./pages/RapportPage";
import Recherche from "./pages/Recherche";
import Statistiques from "./pages/Statistiques";
import Verifier from "./pages/Verifier";

const CLINIQUE: Role[] = ["medecin", "radiologue", "personnel"];

function Protege({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { session, chargement, a } = useAuth();
  const loc = useLocation();
  if (chargement) return <Chargement />;
  if (!session) return <Navigate to="/connexion" state={{ depuis: loc.pathname }} replace />;
  if (roles && !a(...roles)) {
    return (
      <div className="p-8 text-sm text-graphite-700">
        <h1 className="mb-2 text-lg font-semibold text-nuit-900">Accès non autorisé</h1>
        Votre rôle ne donne pas accès à cette page.
      </div>
    );
  }
  return <>{children}</>;
}

function Accueil() {
  const { a } = useAuth();
  if (a(...CLINIQUE, "admin")) return <FileDeTravail />;
  if (a("referent_ia")) return <Navigate to="/admin/modeles" replace />;
  if (a("chercheur")) return <Navigate to="/recherche" replace />;
  return <Aide />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/connexion" element={<Connexion />} />
      <Route path="/verifier/:code" element={<Verifier />} />
      <Route
        element={
          <Protege>
            <Layout />
          </Protege>
        }
      >
        <Route index element={<Accueil />} />
        <Route path="patients" element={<Protege roles={CLINIQUE}><Patients /></Protege>} />
        <Route path="patients/:id" element={<Protege roles={CLINIQUE}><DossierPatient /></Protege>} />
        <Route path="examens/nouveau" element={<Protege roles={CLINIQUE}><NouvelExamen /></Protege>} />
        <Route path="examens/:id/qualite" element={<Protege roles={CLINIQUE}><ControleQualite /></Protege>} />
        <Route path="examens/:id/rapport" element={<Protege roles={CLINIQUE}><RapportPage /></Protege>} />
        <Route path="examens/:id" element={<Protege roles={[...CLINIQUE, "referent_ia"]}><PosteLecture /></Protege>} />
        <Route path="assistant" element={<Protege roles={[...CLINIQUE, "referent_ia"]}><AssistantPage /></Protege>} />
        <Route path="statistiques" element={<Protege roles={["medecin", "radiologue", "admin", "referent_ia"]}><Statistiques /></Protege>} />
        <Route path="admin" element={<Protege roles={["admin", "medecin", "radiologue", "referent_ia"]}><Admin /></Protege>} />
        <Route path="admin/modeles" element={<Protege roles={["referent_ia", "admin"]}><Modeles /></Protege>} />
        <Route path="admin/audit" element={<Protege roles={["admin", "referent_ia"]}><Audit /></Protege>} />
        <Route path="recherche" element={<Protege roles={["chercheur", "referent_ia"]}><Recherche /></Protege>} />
        <Route path="aide" element={<Aide />} />
        <Route path="profil" element={<Profil />} />
        <Route path="*" element={<div className="p-8 text-sm">Page introuvable.</div>} />
      </Route>
    </Routes>
  );
}
