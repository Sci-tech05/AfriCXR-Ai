import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { Bouton, Carte, Chargement, Erreur, Input, Select, Tableau, TitrePage, Vide, td, th } from "../components/ui";
import { api, qs, telecharger } from "../lib/api";
import { dateHeure } from "../lib/format";

interface Evt {
  id: number;
  date: string;
  utilisateur: string | null;
  action: string;
  objet: string | null;
  details: Record<string, unknown>;
  adresse: string | null;
  technique: boolean;
}

export default function Audit() {
  const [action, setAction] = useState("");
  const [utilisateur, setUtilisateur] = useState("");
  const [objet, setObjet] = useState("");
  const [du, setDu] = useState("");
  const [au, setAu] = useState("");
  const filtres = { action, utilisateur, objet, du, au };
  const r = useQuery({ queryKey: ["audit", filtres], queryFn: () => api.get<{ evenements: Evt[]; actions: string[] }>(`/api/admin/audit${qs(filtres)}`) });

  return (
    <div className="p-6">
      <TitrePage
        titre="Journal d'audit"
        sousTitre="Qui a fait quoi, quand — journal en ajout seul, non modifiable"
        actions={<Bouton icone={<Download size={16} />} onClick={() => telecharger(`/api/admin/audit${qs({ ...filtres, format: "csv", limite: 5000 })}`, "journal_audit.csv")}>Exporter</Bouton>}
      />
      <Carte>
        <div className="-m-4 mb-0 flex flex-wrap gap-3 border-b border-graphite-200 p-4">
          <Select value={action} onChange={(e) => setAction(e.target.value)} className="w-56" aria-label="Action">
            <option value="">Toutes les actions</option>
            {r.data?.actions.map((x) => <option key={x}>{x}</option>)}
          </Select>
          <Input placeholder="Utilisateur" value={utilisateur} onChange={(e) => setUtilisateur(e.target.value)} className="w-48" />
          <Input placeholder="Objet (ex. EX-2026-…)" value={objet} onChange={(e) => setObjet(e.target.value)} className="w-56" />
          <Input type="date" value={du} onChange={(e) => setDu(e.target.value)} className="w-40" aria-label="Du" />
          <Input type="date" value={au} onChange={(e) => setAu(e.target.value)} className="w-40" aria-label="Au" />
        </div>
        <div className="-mx-4 -mb-4">
          {r.isLoading ? <Chargement /> : r.error ? <div className="p-4"><Erreur erreur={r.error} /></div> : !r.data?.evenements.length ? <Vide>Aucun événement.</Vide> : (
            <Tableau>
              <thead><tr><th className={th}>Date</th><th className={th}>Utilisateur</th><th className={th}>Action</th><th className={th}>Objet</th><th className={th}>Détails</th><th className={th}>Poste</th></tr></thead>
              <tbody>
                {r.data.evenements.map((e) => (
                  <tr key={e.id}>
                    <td className={`${td} whitespace-nowrap tabular`}>{dateHeure(e.date)}</td>
                    <td className={td}>{e.utilisateur ?? (e.technique ? <span className="text-graphite-500">système</span> : "—")}</td>
                    <td className={`${td} font-mono text-xs`}>{e.action}</td>
                    <td className={`${td} font-mono text-xs`}>{e.objet ?? "—"}</td>
                    <td className={`${td} max-w-md truncate font-mono text-xs text-graphite-500`} title={JSON.stringify(e.details)}>{Object.keys(e.details).length ? JSON.stringify(e.details) : ""}</td>
                    <td className={`${td} text-xs text-graphite-500`}>{e.adresse ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </Tableau>
          )}
        </div>
      </Carte>
    </div>
  );
}
