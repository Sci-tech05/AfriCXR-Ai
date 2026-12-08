import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Alerte, Bouton, Carte, Case, Chargement, Champ, Select, Textarea, TitrePage, Vide } from "../components/ui";
import Viewer, { type Zone } from "../components/Viewer";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { CLASSES, LIBELLE_CLASSE } from "../lib/format";

interface FileRech {
  active: boolean;
  avis?: string;
  examens: { id: number; pseudo_image: string; annotations: number }[];
}

export default function Recherche() {
  const { a } = useAuth();
  const qc = useQueryClient();
  const f = useQuery({ queryKey: ["recherche"], queryFn: () => api.get<FileRech>("/api/recherche/file") });
  const [sel, setSel] = useState<number | null>(null);
  const [etiquettes, setEtiquettes] = useState<string[]>([]);
  const [zones, setZones] = useState<Zone[]>([]);
  const [dessin, setDessin] = useState(false);
  const [qualite, setQualite] = useState("acceptable");
  const [commentaire, setCommentaire] = useState("");
  const enreg = useMutation({
    mutationFn: () => api.post(`/api/recherche/${sel}/annotations`, { etiquettes, zones, qualite, commentaire }),
    onSuccess: () => {
      setEtiquettes([]);
      setZones([]);
      setCommentaire("");
      qc.invalidateQueries({ queryKey: ["recherche"] });
    },
  });

  if (f.isLoading) return <Chargement />;
  if (!f.data?.active)
    return (
      <div className="p-6">
        <TitrePage titre="Annotation et données de recherche" />
        <Alerte ton="info" titre="Module désactivé">Ce module est désactivé par défaut. L'administrateur peut l'activer avec la référence de l'avis du comité d'éthique.</Alerte>
      </div>
    );

  return (
    <div className="p-6">
      <TitrePage titre="Annotation et données de recherche" sousTitre={`Protocole approuvé — avis ${f.data.avis}. Images pseudonymisées, consentement recherche recueilli.`} />
      <div className="grid gap-5 xl:grid-cols-[260px_minmax(0,1fr)_320px]">
        <Carte titre="Images éligibles">
          {f.data.examens.length === 0 ? <Vide>Aucune image éligible.</Vide> : (
            <ul className="space-y-1">
              {f.data.examens.map((e) => (
                <li key={e.id}>
                  <button onClick={() => setSel(e.id)} className={`flex w-full justify-between rounded px-2 py-1.5 text-sm ${sel === e.id ? "bg-nuit-900 text-white" : "hover:bg-graphite-100"}`}>
                    <span className="font-mono">{e.pseudo_image}</span>
                    <span className="text-xs opacity-70">{e.annotations} annot.</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Carte>
        <div className="h-[600px] overflow-hidden rounded-lg">
          {sel ? (
            <Viewer key={sel} imageUrl={`/api/examens/${sel}/image`} largeur={1024} hauteur={1024} zones={zones} zoneActive={dessin} onZone={(z) => { setZones([...zones, z]); setDessin(false); }} />
          ) : <div className="flex h-full items-center justify-center bg-nuit-950 text-sm text-graphite-400">Sélectionnez une image</div>}
        </div>
        <Carte titre="Annotation">
          <div className="space-y-3">
            <div className="grid grid-cols-1 gap-1.5">
              {CLASSES.map((c) => (
                <Case key={c} label={LIBELLE_CLASSE[c]} checked={etiquettes.includes(c)} onChange={(e) => setEtiquettes(e.target.checked ? [...etiquettes, c] : etiquettes.filter((x) => x !== c))} />
              ))}
            </div>
            <Bouton taille="sm" onClick={() => setDessin(true)} disabled={!sel}>Dessiner une zone ({zones.length})</Bouton>
            <Champ label="Qualité">
              <Select value={qualite} onChange={(e) => setQualite(e.target.value)}>
                <option value="acceptable">Acceptable</option>
                <option value="limite">Limite</option>
                <option value="insuffisante">Insuffisante</option>
              </Select>
            </Champ>
            <Champ label="Commentaire"><Textarea rows={3} value={commentaire} onChange={(e) => setCommentaire(e.target.value)} /></Champ>
            <Bouton variante="primaire" className="w-full" disabled={!sel || !a("chercheur") || enreg.isPending} onClick={() => enreg.mutate()}>Enregistrer l'annotation</Bouton>
            <p className="text-xs text-graphite-500">Double lecture et arbitrage : chaque image doit être annotée par deux annotateurs indépendants.</p>
          </div>
        </Carte>
      </div>
    </div>
  );
}
