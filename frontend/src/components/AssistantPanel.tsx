import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Bot, Flag, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, qs } from "../lib/api";
import type { Echange } from "../lib/types";
import { Bouton, Modale, Textarea } from "./ui";

const RAPIDES_EXAMEN = [
  "Expliquer ce résultat",
  "Pourquoi l'IA s'est-elle abstenue ?",
  "Quelles zones ont influencé le score TB ?",
  "Que prévoit le protocole national en cas de suspicion de TB ?",
  "Proposer un brouillon de conclusion",
];
const RAPIDES_GENERAL = [
  "Comment interpréter un score ?",
  "Que signifie une analyse non concluante ?",
  "Quelles sont les limites de l'outil ?",
  "À quoi sert la carte d'attention ?",
];

export default function AssistantPanel({ examenId, onInserer }: { examenId?: number; onInserer?: (texte: string) => void }) {
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const [signal, setSignal] = useState<Echange | null>(null);
  const [motif, setMotif] = useState("");
  const fin = useRef<HTMLDivElement>(null);
  const cle = ["assistant", examenId ?? "general"];
  const hist = useQuery({ queryKey: cle, queryFn: () => api.get<Echange[]>(`/api/assistant/historique${qs({ examen_id: examenId })}`) });
  const poser = useMutation({
    mutationFn: (q: string) => api.post<Echange>("/api/assistant/questions", { question: q, examen_id: examenId }),
    onSuccess: () => {
      setQuestion("");
      qc.invalidateQueries({ queryKey: cle });
    },
  });
  const signaler = useMutation({
    mutationFn: () => api.post(`/api/assistant/echanges/${signal!.id}/signaler`, { motif }),
    onSuccess: () => {
      setSignal(null);
      setMotif("");
      qc.invalidateQueries({ queryKey: cle });
    },
  });
  useEffect(() => {
    fin.current?.scrollIntoView({ behavior: "smooth" });
  }, [hist.data, poser.isPending]);

  const echanges = hist.data ?? [];
  const rapides = examenId ? RAPIDES_EXAMEN : RAPIDES_GENERAL;

  return (
    <div className="flex h-full flex-col">
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        {echanges.length === 0 && (
          <div className="text-sm text-graphite-500">
            <p className="mb-2 flex items-center gap-2 font-medium text-graphite-700"><Bot size={16} /> Posez une question en français.</p>
            <p>L'assistant explique les résultats de l'analyse, répond à vos questions en s'appuyant sur la base documentaire validée et cite ses sources. Il ne pose jamais de diagnostic.</p>
          </div>
        )}
        {echanges.map((e) => (
          <div key={e.id} className="space-y-2">
            <div className="ml-8 rounded-lg bg-nuit-900 px-3 py-2 text-sm text-white">{e.question}</div>
            <div className="mr-4 rounded-lg border border-graphite-200 bg-white px-3 py-2 text-sm text-graphite-900">
              <p className="whitespace-pre-line">{e.reponse}</p>
              {e.brouillon && (
                <div className="mt-2 rounded border border-dashed border-bleu-600 bg-bleu-100/40 p-2">
                  <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-bleu-700">Brouillon</div>
                  <p className="text-sm">{e.brouillon}</p>
                  {onInserer && (
                    <Bouton taille="sm" className="mt-2" onClick={() => onInserer(e.brouillon!)}>Insérer dans la conclusion</Bouton>
                  )}
                </div>
              )}
              {e.sources.length > 0 && (
                <ul className="mt-2 space-y-0.5 border-t border-graphite-100 pt-2 text-xs text-graphite-500">
                  {e.sources.map((s, i) => (
                    <li key={i}>Source : {s.document} — {s.section}</li>
                  ))}
                </ul>
              )}
              <div className="mt-2 flex items-center justify-between text-[11px] text-graphite-500">
                <span className="italic">{e.mention}</span>
                <button
                  className={clsx("flex items-center gap-1 hover:text-accent-700", e.signale && "text-accent-700")}
                  disabled={e.signale}
                  onClick={() => setSignal(e)}
                  title="Signaler une réponse incorrecte au référent IA"
                >
                  <Flag size={12} /> {e.signale ? "Signalée" : "Signaler"}
                </button>
              </div>
            </div>
          </div>
        ))}
        {poser.isPending && <p className="text-sm text-graphite-500">L'assistant rédige sa réponse…</p>}
        {poser.error && <p className="text-sm text-accent-700">{(poser.error as Error).message}</p>}
        <div ref={fin} />
      </div>
      <div className="border-t border-graphite-200 p-3">
        <div className="mb-2 flex flex-wrap gap-1.5">
          {rapides.map((r) => (
            <button key={r} onClick={() => poser.mutate(r)} disabled={poser.isPending} className="rounded-full border border-graphite-200 bg-white px-2.5 py-1 text-xs text-graphite-700 hover:border-nuit-600 hover:text-nuit-900">
              {r}
            </button>
          ))}
        </div>
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (question.trim().length > 1) poser.mutate(question.trim());
          }}
        >
          <Textarea
            rows={2}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Votre question…"
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (question.trim().length > 1) poser.mutate(question.trim());
              }
            }}
          />
          <Bouton type="submit" variante="primaire" disabled={poser.isPending} aria-label="Envoyer" className="h-auto"><Send size={16} /></Bouton>
        </form>
      </div>
      <Modale
        ouvert={!!signal}
        titre="Signaler une réponse incorrecte"
        onFermer={() => setSignal(null)}
        pied={
          <>
            <Bouton onClick={() => setSignal(null)}>Annuler</Bouton>
            <Bouton variante="primaire" disabled={motif.trim().length < 3} onClick={() => signaler.mutate()}>Envoyer au référent IA</Bouton>
          </>
        }
      >
        <Textarea rows={3} value={motif} onChange={(e) => setMotif(e.target.value)} placeholder="Qu'est-ce qui est incorrect ?" />
      </Modale>
    </div>
  );
}
