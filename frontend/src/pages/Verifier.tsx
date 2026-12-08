import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router";
import { Alerte, Carte, Chargement } from "../components/ui";
import { api } from "../lib/api";
import { dateHeure } from "../lib/format";

interface Info {
  trouve: boolean;
  examen?: string;
  version?: number;
  statut?: "final" | "remplace";
  etablissement?: string;
  pseudonyme?: string;
  date?: string;
  valideur?: string;
  empreinte_contenu?: string;
}

/** Page ouverte par le QR code du rapport, sur le réseau du centre. */
export default function Verifier() {
  const { code } = useParams();
  const r = useQuery({ queryKey: ["verifier", code], queryFn: () => api.get<Info>(`/api/verifier/${code}`) });
  const [res, setRes] = useState<{ conforme: boolean } | null>(null);

  const verifier = async (f?: File) => {
    if (!f) return;
    const fd = new FormData();
    fd.append("fichier", f);
    setRes(await api.post(`/api/verifier/${code}`, fd));
  };

  return (
    <div className="flex min-h-full items-start justify-center bg-graphite-50 p-6 pt-16">
      <div className="w-full max-w-xl space-y-4">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="h-10 w-10" />
          <div>
            <div className="font-semibold text-nuit-900">AfriCXR-AI</div>
            <div className="text-sm text-graphite-500">Vérification d'un rapport</div>
          </div>
        </div>
        {r.isLoading ? <Chargement /> : !r.data?.trouve ? (
          <Alerte ton="priorite" titre="Document non reconnu">Ce code de vérification ne correspond à aucun rapport émis par ce centre.</Alerte>
        ) : (
          <>
            {r.data.statut === "remplace" ? (
              <Alerte ton="attention" titre="Rapport remplacé">Ce rapport a été remplacé par une version plus récente. Consultez la dernière version.</Alerte>
            ) : (
              <Alerte ton="info" titre="Rapport authentique">Ce rapport a été émis par {r.data.etablissement} et est la version en vigueur.</Alerte>
            )}
            <Carte titre="Informations du rapport">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                <dt className="text-graphite-500">Examen</dt><dd className="font-mono">{r.data.examen}</dd>
                <dt className="text-graphite-500">Version</dt><dd>{r.data.version}</dd>
                <dt className="text-graphite-500">Patient (pseudonyme)</dt><dd className="font-mono">{r.data.pseudonyme}</dd>
                <dt className="text-graphite-500">Validé par</dt><dd>{r.data.valideur}</dd>
                <dt className="text-graphite-500">Date</dt><dd>{dateHeure(r.data.date)}</dd>
                <dt className="text-graphite-500">Empreinte du contenu</dt><dd className="font-mono text-xs break-all">{r.data.empreinte_contenu}</dd>
              </dl>
            </Carte>
            <Carte titre="Vérifier que le fichier n'a pas été modifié">
              <p className="mb-3 text-sm text-graphite-700">Sélectionnez le fichier PDF en votre possession : son empreinte sera comparée à celle enregistrée.</p>
              <input type="file" accept="application/pdf" onChange={(e) => verifier(e.target.files?.[0])} className="text-sm" />
              {res && (
                <div className={`mt-4 flex items-center gap-2 rounded-md p-3 text-sm font-medium ${res.conforme ? "bg-sauge-100 text-sauge-700" : "bg-accent-100 text-accent-700"}`}>
                  {res.conforme ? <CheckCircle2 size={18} /> : <ShieldAlert size={18} />}
                  {res.conforme ? "Document conforme : identique à l'original." : "Document non conforme : le fichier a été modifié ou ne correspond pas."}
                </div>
              )}
            </Carte>
          </>
        )}
      </div>
    </div>
  );
}
