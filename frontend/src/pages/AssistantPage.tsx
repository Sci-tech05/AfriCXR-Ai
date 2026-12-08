import { useMutation, useQuery } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useState } from "react";
import AssistantPanel from "../components/AssistantPanel";
import { Alerte, Bouton, Carte, Champ, Erreur, Input, Modale, Select, TitrePage } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateHeure } from "../lib/format";

const NATURES = { national: "Guide du programme national", reference: "Référence internationale", autre: "Document validé" };

interface Docs {
  documents: { fichier: string; titre: string; nature: "national" | "reference" | "autre"; sections: string[]; extraits: number }[];
  moteur: "regles" | "llm_local" | "claude";
  modele: string | null;
}

export default function AssistantPage() {
  const { a } = useAuth();
  const docs = useQuery({ queryKey: ["docs"], queryFn: () => api.get<Docs>("/api/assistant/documents") });
  const sig = useQuery({
    queryKey: ["signalements"],
    queryFn: () => api.get<{ id: number; question: string; reponse: string; motif: string; cree_le: string }[]>("/api/assistant/signalements"),
    enabled: a("referent_ia"),
  });
  const [ajout, setAjout] = useState(false);
  const [titre, setTitre] = useState("");
  const [fichier, setFichier] = useState<File | null>(null);
  const [nature, setNature] = useState<keyof typeof NATURES>("national");
  const [ouvert, setOuvert] = useState<string | null>(null);
  const ajouter = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append("titre", titre);
      fd.append("nature", nature);
      fd.append("fichier", fichier!);
      return api.post("/api/assistant/documents", fd);
    },
    onSuccess: () => {
      setAjout(false);
      docs.refetch();
    },
  });

  return (
    <div className="p-6">
      <TitrePage titre="Assistant IA" sousTitre="Questions générales : protocoles, utilisation du logiciel, limites de l'outil" />
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="h-[calc(100vh-11rem)] min-h-[500px] overflow-hidden rounded-lg border border-graphite-200 bg-graphite-50">
          <AssistantPanel />
        </div>
        <div className="space-y-4">
          <Alerte ton="info">
            L'assistant fonctionne hors ligne, ne reçoit jamais le nom du patient, cite ses sources et répond « je ne sais pas » si la base documentaire ne contient pas la réponse. Il ne pose jamais de diagnostic.
          </Alerte>
          <Carte
            titre="Base documentaire validée"
            actions={a("medecin", "radiologue") && <Bouton taille="sm" icone={<FileUp size={14} />} onClick={() => setAjout(true)}>Ajouter</Bouton>}
          >
            <p className="mb-2 text-xs text-graphite-500">Moteur : {docs.data?.moteur === "claude" ? `Claude (${docs.data.modele}), API Anthropic : seules des données non identifiantes sont transmises` : docs.data?.moteur === "llm_local" ? "modèle de langage local" : "règles + recherche documentaire (sans modèle de langage). Ajoutez AFRICXR_ANTHROPIC_API_KEY pour activer Claude."}</p>
            <ul className="space-y-2 text-sm">
              {docs.data?.documents.map((d) => (
                <li key={d.fichier}>
                  <div className="font-medium">{d.titre}</div>
                  <div className="text-xs text-graphite-500">
                    {NATURES[d.nature] ?? d.nature} · {d.sections.length} section{d.sections.length > 1 ? "s" : ""}
                    {d.sections.length > 6 && (
                      <button className="ml-1 text-bleu-700 hover:underline" onClick={() => setOuvert(ouvert === d.fichier ? null : d.fichier)}>
                        {ouvert === d.fichier ? "masquer" : "voir"}
                      </button>
                    )}
                  </div>
                  {(d.sections.length <= 6 || ouvert === d.fichier) && (
                    <div className="mt-1 max-h-64 overflow-y-auto text-xs text-graphite-500">{d.sections.join(" · ")}</div>
                  )}
                </li>
              ))}
            </ul>
          </Carte>
          {a("referent_ia") && (
            <Carte titre="Réponses signalées">
              {sig.data?.length ? (
                <ul className="space-y-3 text-sm">
                  {sig.data.map((s) => (
                    <li key={s.id} className="rounded border border-graphite-200 p-2">
                      <div className="text-xs text-graphite-500">{dateHeure(s.cree_le)}</div>
                      <div className="font-medium">{s.question}</div>
                      <div className="text-xs text-accent-700">Motif : {s.motif}</div>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-sm text-graphite-500">Aucun signalement.</p>}
            </Carte>
          )}
        </div>
      </div>
      <Modale ouvert={ajout} titre="Ajouter un document validé" onFermer={() => setAjout(false)}
        pied={<><Bouton onClick={() => setAjout(false)}>Annuler</Bouton><Bouton variante="primaire" disabled={!titre || !fichier || ajouter.isPending} onClick={() => ajouter.mutate()}>{ajouter.isPending ? "Import en cours…" : "Ajouter"}</Bouton></>}>
        <p className="text-sm text-graphite-700">En ajoutant ce document, vous attestez l'avoir validé en tant que référent médical. Formats : PDF (texte, non scanné), Markdown ou texte. Un PDF est découpé selon ses signets ; l'assistant cite la section et la page.</p>
        <Champ label="Titre du document"><Input value={titre} onChange={(e) => setTitre(e.target.value)} /></Champ>
        <Champ label="Nature" aide="Le guide du programme national prévaut sur les références internationales.">
          <Select value={nature} onChange={(e) => setNature(e.target.value as keyof typeof NATURES)}>
            {Object.entries(NATURES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </Champ>
        <input type="file" accept=".pdf,.md,.txt" onChange={(e) => setFichier(e.target.files?.[0] ?? null)} className="text-sm" />
        {ajouter.error && <Erreur erreur={ajouter.error} />}
      </Modale>
    </div>
  );
}
