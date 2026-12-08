import { useQuery } from "@tanstack/react-query";
import { Columns2, FileDown, FilePlus2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { BadgePriorite, BadgeStatut, Bouton, Carte, Chargement, Erreur, TitrePage, Vide } from "../components/ui";
import { api, telecharger } from "../lib/api";
import { dateHeure } from "../lib/format";
import type { ExamenResume, Patient } from "../lib/types";
import { useImageProtegee } from "../lib/useImage";

interface Dossier {
  patient: Patient;
  examens: (ExamenResume & { a_image: boolean })[];
  chronologie: { date: string; type: string; texte: string; examen_id: number }[];
}

function Miniature({ id }: { id: number }) {
  const { src } = useImageProtegee(`/api/examens/${id}/image`);
  return (
    <div className="aspect-square w-full overflow-hidden rounded bg-nuit-950">
      {src && <img src={src} alt="" className="h-full w-full object-contain" />}
    </div>
  );
}

const ANTECEDENTS: Record<string, string> = { tb: "Antécédent de TB", vih: "Statut VIH", contact_tb: "Contact TB", autres: "Autres" };

export default function DossierPatient() {
  const { id } = useParams();
  const nav = useNavigate();
  const [compare, setCompare] = useState<number[]>([]);
  const d = useQuery({ queryKey: ["patient", id], queryFn: () => api.get<Dossier>(`/api/patients/${id}`) });
  if (d.isLoading) return <Chargement />;
  if (d.error || !d.data) return <div className="p-6"><Erreur erreur={d.error} /></div>;
  const { patient: p, examens, chronologie } = d.data;
  const avecImage = examens.filter((e) => e.a_image && e.statut !== "annule");

  const basculer = (eid: number) =>
    setCompare((c) => (c.includes(eid) ? c.filter((x) => x !== eid) : [...c.slice(-1), eid]));

  return (
    <div className="p-6">
      <TitrePage
        titre={p.identite ? `${p.identite.nom} ${p.identite.prenom}` : p.pseudonyme}
        sousTitre={<span className="font-mono">{p.pseudonyme}</span>}
        actions={
          <>
            {compare.length === 2 && (
              <Bouton icone={<Columns2 size={16} />} onClick={() => nav(`/examens/${compare[1]}?comparer=${compare[0]}`)}>
                Comparer les 2 examens
              </Bouton>
            )}
            <Bouton variante="primaire" icone={<FilePlus2 size={16} />} onClick={() => nav(`/examens/nouveau?patient=${p.id}`)}>
              Ajouter un examen
            </Bouton>
          </>
        }
      />
      <div className="grid gap-5 lg:grid-cols-3">
        <Carte titre="Identité et antécédents">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
            <dt className="text-graphite-500">Pseudonyme</dt>
            <dd className="font-mono">{p.pseudonyme}</dd>
            <dt className="text-graphite-500">N° de dossier</dt>
            <dd>{p.identite?.numero_dossier || "—"}</dd>
            <dt className="text-graphite-500">Sexe</dt>
            <dd>{p.sexe === "F" ? "Féminin" : "Masculin"}</dd>
            <dt className="text-graphite-500">Âge</dt>
            <dd className="tabular">{p.age ?? "?"} ans {p.date_naissance && <span className="text-graphite-500">({p.date_naissance})</span>}</dd>
            {Object.entries(p.antecedents).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-graphite-500">{ANTECEDENTS[k] ?? k}</dt>
                <dd>{v === true ? "Oui" : v === false ? "Non" : String(v)}</dd>
              </div>
            ))}
          </dl>
        </Carte>

        <Carte titre="Radiographies" className="lg:col-span-2">
          {avecImage.length === 0 ? (
            <Vide>Aucune radiographie.</Vide>
          ) : (
            <>
              <p className="mb-3 text-xs text-graphite-500">Cochez deux examens pour les comparer côte à côte dans le poste de lecture.</p>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
                {avecImage.map((e) => (
                  <div key={e.id} className="rounded-md border border-graphite-200 p-2">
                    <Link to={`/examens/${e.id}`}><Miniature id={e.id} /></Link>
                    <div className="mt-2 flex items-center justify-between gap-1">
                      <span className="font-mono text-xs">{e.numero}</span>
                      <input type="checkbox" checked={compare.includes(e.id)} onChange={() => basculer(e.id)} aria-label={`Comparer ${e.numero}`} className="accent-nuit-900" />
                    </div>
                    <div className="mt-1 text-xs text-graphite-500 tabular">{dateHeure(e.date)}</div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1">
                      <BadgeStatut statut={e.statut} />
                      <BadgePriorite priorite={e.priorite} />
                    </div>
                    {e.a_rapport && (
                      <Bouton taille="sm" variante="lien" className="mt-1.5 text-xs" icone={<FileDown size={13} />}
                        onClick={() => telecharger(`/api/examens/${e.id}/rapport.pdf`, `AfriCXR_${e.numero}_v${e.rapport_version}.pdf`)}>
                        Rapport v{e.rapport_version}
                      </Bouton>
                    )}
                  </div>
                ))}
              </div>
            </>
          )}
        </Carte>

        <Carte titre="Chronologie" className="lg:col-span-3">
          {chronologie.length === 0 ? (
            <Vide>Aucun événement.</Vide>
          ) : (
            <ol className="relative ml-2 border-l border-graphite-200">
              {chronologie.map((ev, i) => (
                <li key={i} className="mb-3 ml-4">
                  <span className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full border-2 border-white bg-nuit-600" />
                  <div className="text-xs text-graphite-500 tabular">{dateHeure(ev.date)}</div>
                  <Link to={`/examens/${ev.examen_id}`} className="text-sm text-graphite-900 hover:underline">{ev.texte}</Link>
                </li>
              ))}
            </ol>
          )}
        </Carte>
      </div>
    </div>
  );
}
