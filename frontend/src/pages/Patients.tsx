import { useQuery } from "@tanstack/react-query";
import { FilePlus2, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { Bouton, Carte, Chargement, Erreur, Input, Tableau, TitrePage, Vide, td, th } from "../components/ui";
import { api, qs } from "../lib/api";
import { dateHeure } from "../lib/format";
import type { Patient } from "../lib/types";

export default function Patients() {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [terme, setTerme] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTerme(q), 250);
    return () => clearTimeout(t);
  }, [q]);
  const res = useQuery({ queryKey: ["patients", terme], queryFn: () => api.get<Patient[]>(`/api/patients${qs({ q: terme })}`) });

  return (
    <div className="p-6">
      <TitrePage
        titre="Patients"
        sousTitre="Recherche par nom, numéro de dossier de l'établissement ou pseudonyme AfriCXR"
        actions={<Bouton variante="primaire" icone={<FilePlus2 size={16} />} onClick={() => nav("/examens/nouveau")}>Nouveau patient / examen</Bouton>}
      />
      <Carte>
        <div className="relative mb-4 max-w-lg">
          <Search size={16} className="absolute top-3 left-3 text-graphite-400" />
          <Input autoFocus className="pl-9" placeholder="Nom, n° de dossier ou PAT-XXXXXX" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher un patient" />
        </div>
        <div className="-mx-4 -mb-4">
          {res.isLoading ? (
            <Chargement />
          ) : res.error ? (
            <div className="p-4"><Erreur erreur={res.error} /></div>
          ) : !res.data?.length ? (
            <Vide>Aucun patient trouvé.</Vide>
          ) : (
            <Tableau>
              <thead>
                <tr>
                  <th className={th}>Pseudonyme</th>
                  <th className={th}>Nom</th>
                  <th className={th}>N° de dossier</th>
                  <th className={th}>Sexe / âge</th>
                  <th className={th}>Dernier examen</th>
                </tr>
              </thead>
              <tbody>
                {res.data.map((p) => (
                  <tr key={p.id} className="cursor-pointer hover:bg-graphite-50" onClick={() => nav(`/patients/${p.id}`)}>
                    <td className={`${td} font-mono text-[13px] font-medium text-nuit-900`}>{p.pseudonyme}</td>
                    <td className={td}>{p.identite ? `${p.identite.nom} ${p.identite.prenom}` : "—"}</td>
                    <td className={`${td} text-graphite-700`}>{p.identite?.numero_dossier || "—"}</td>
                    <td className={td}>{p.sexe} · {p.age ?? "?"} ans</td>
                    <td className={`${td} tabular text-graphite-700`}>{dateHeure(p.dernier_examen)}</td>
                  </tr>
                ))}
              </tbody>
            </Tableau>
          )}
        </div>
      </Carte>
      <p className="mt-3 text-xs text-graphite-500">Les identités sont stockées chiffrées et ne sont jamais transmises au service d'IA, qui ne connaît que le pseudonyme.</p>
    </div>
  );
}
