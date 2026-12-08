import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Bouton, Carte, Chargement, Erreur, Select, TitrePage, td, th } from "../components/ui";
import { api, qs, telecharger } from "../lib/api";
import { LIBELLE_CLASSE, LIBELLE_PRIORITE } from "../lib/format";
import type { Priorite } from "../lib/types";

interface Stats {
  total: number;
  volumes: { jour: string; n: number }[];
  delais: { analyse_s_moyen: number | null; validation_min_median: number | null };
  priorites: Record<string, number>;
  qualite_par_appareil: { appareil: string; refus: number; total: number; taux: number }[];
  taux_abstention: number | null;
  concordance: Record<string, number>;
  tb_orientees: number;
  derive: ({ semaine: string; n: number } & Record<string, number>)[];
  appareils: string[];
}

const pct = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `${(x * 100).toFixed(1).replace(".", ",")} %`);
const AXE = { fontSize: 11, fill: "#64707f" };
const SERIES: Record<string, string> = { tuberculose: "#172338", pneumonie: "#2a62c4", pneumothorax: "#8a94a1" };

function Indicateur({ label, valeur, sous }: { label: string; valeur: string | number; sous?: string }) {
  return (
    <div className="rounded-lg border border-graphite-200 bg-white px-4 py-3">
      <div className="text-2xl font-semibold text-nuit-900 tabular">{valeur}</div>
      <div className="text-xs text-graphite-500">{label}</div>
      {sous && <div className="mt-1 text-[11px] text-graphite-400">{sous}</div>}
    </div>
  );
}

export default function Statistiques() {
  const [jours, setJours] = useState(30);
  const [appareil, setAppareil] = useState("");
  const s = useQuery({ queryKey: ["stats", jours, appareil], queryFn: () => api.get<Stats>(`/api/statistiques${qs({ jours, appareil })}`) });
  const d = s.data;
  const valides = d ? Object.values(d.concordance).reduce((a, b) => a + b, 0) : 0;

  return (
    <div className="p-6">
      <TitrePage
        titre="Statistiques de l'établissement"
        sousTitre="Activité et comportement de l'IA — aucune donnée nominative"
        actions={
          <>
            <Select value={jours} onChange={(e) => setJours(Number(e.target.value))} className="w-40" aria-label="Période">
              <option value={7}>7 derniers jours</option>
              <option value={30}>30 derniers jours</option>
              <option value={90}>3 derniers mois</option>
              <option value={365}>12 derniers mois</option>
            </Select>
            <Select value={appareil} onChange={(e) => setAppareil(e.target.value)} className="w-48" aria-label="Appareil">
              <option value="">Tous les appareils</option>
              {d?.appareils.map((a) => <option key={a}>{a}</option>)}
            </Select>
            <Bouton icone={<Download size={16} />} onClick={() => telecharger(`/api/statistiques${qs({ jours, appareil, format: "csv" })}`, "statistiques_anonymisees.csv")}>Export CSV anonymisé</Bouton>
          </>
        }
      />
      {s.isLoading ? <Chargement /> : s.error || !d ? <Erreur erreur={s.error} /> : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
            <Indicateur label="Examens" valeur={d.total} />
            <Indicateur label="Délai moyen arrivée → analyse" valeur={d.delais.analyse_s_moyen !== null ? `${d.delais.analyse_s_moyen} s` : "—"} />
            <Indicateur label="Délai médian arrivée → validation" valeur={d.delais.validation_min_median !== null ? `${d.delais.validation_min_median} min` : "—"} />
            <Indicateur label="Taux d'abstention" valeur={pct(d.taux_abstention)} />
            <Indicateur label="Concordance IA / médecin" valeur={valides ? pct((d.concordance.valide ?? 0) / valides) : "—"} sous={`${d.concordance.valide ?? 0} confirmés · ${d.concordance.modifie ?? 0} modifiés · ${d.concordance.rejete ?? 0} rejetés`} />
            <Indicateur label="Suspicions TB orientées vers un test" valeur={d.tb_orientees} />
          </div>
          <div className="grid gap-5 xl:grid-cols-2">
            <Carte titre="Volume par jour">
              <div className="h-60">
                <ResponsiveContainer>
                  <BarChart data={d.volumes} margin={{ left: -20, right: 8, top: 8 }}>
                    <CartesianGrid vertical={false} stroke="#eef1f5" />
                    <XAxis dataKey="jour" tick={AXE} tickFormatter={(v: string) => v.slice(5).split("-").reverse().join("/")} interval="preserveStartEnd" minTickGap={24} />
                    <YAxis allowDecimals={false} tick={AXE} />
                    <Tooltip formatter={(v) => [v, "Examens"]} labelFormatter={(l) => String(l).split("-").reverse().join("/")} />
                    <Bar dataKey="n" fill="#2b3d5b" radius={[2, 2, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Carte>
            <Carte titre="Répartition des priorités">
              <ul className="space-y-2">
                {Object.entries(d.priorites).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                  <li key={k} className="grid grid-cols-[10rem_1fr_3rem] items-center gap-3 text-sm">
                    <span className="text-graphite-700">{LIBELLE_PRIORITE[k as Priorite] ?? "En attente"}</span>
                    <div className="h-2 rounded-full bg-graphite-100">
                      <div className={`h-2 rounded-full ${k === "urgent" || k === "prioritaire" ? "bg-accent-600" : "bg-nuit-600"}`} style={{ width: `${(v / Math.max(1, d.total)) * 100}%` }} />
                    </div>
                    <span className="text-right tabular">{v}</span>
                  </li>
                ))}
              </ul>
            </Carte>
            <Carte titre="Qualité insuffisante par appareil">
              <table className="w-full text-sm tabular">
                <thead><tr><th className={th}>Appareil</th><th className={`${th} text-right`}>Refus</th><th className={`${th} text-right`}>Examens</th><th className={`${th} text-right`}>Taux</th></tr></thead>
                <tbody>
                  {d.qualite_par_appareil.map((q) => (
                    <tr key={q.appareil}><td className={td}>{q.appareil}</td><td className={`${td} text-right`}>{q.refus}</td><td className={`${td} text-right`}>{q.total}</td><td className={`${td} text-right font-medium`}>{pct(q.taux)}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-graphite-500">Un taux de refus élevé sur un appareil peut signaler un déréglage.</p>
            </Carte>
            <Carte titre="Score médian par semaine (signal de dérive du modèle)">
              <div className="h-60">
                <ResponsiveContainer>
                  <LineChart data={d.derive} margin={{ left: -20, right: 8, top: 8 }}>
                    <CartesianGrid vertical={false} stroke="#eef1f5" />
                    <XAxis dataKey="semaine" tick={AXE} />
                    <YAxis domain={[0, 1]} tick={AXE} />
                    <Tooltip formatter={(v, n) => [Number(v).toFixed(2).replace(".", ","), LIBELLE_CLASSE[String(n)] ?? n]} />
                    {Object.entries(SERIES).map(([k, c]) => (
                      <Line key={k} dataKey={k} stroke={c} strokeWidth={2} dot={{ r: 3 }} />
                    ))}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-2 flex gap-4 text-xs text-graphite-700">
                {Object.entries(SERIES).map(([k, c]) => (
                  <span key={k} className="flex items-center gap-1.5"><span className="h-0.5 w-4" style={{ background: c }} />{LIBELLE_CLASSE[k]}</span>
                ))}
              </div>
            </Carte>
          </div>
        </div>
      )}
    </div>
  );
}
