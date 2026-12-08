import { Search } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Alerte, Carte, Input, TitrePage } from "../components/ui";

interface Section {
  titre: string;
  contenu: ReactNode;
  texte: string;
}

const S = (titre: string, texte: string, contenu?: ReactNode): Section => ({ titre, texte, contenu: contenu ?? <p>{texte}</p> });

const SECTIONS: Section[] = [
  S(
    "Principe d'utilisation",
    "AfriCXR-AI est un outil d'aide à la décision, jamais un dispositif de diagnostic autonome. Les résultats de l'IA sont des scores de suspicion et un niveau de priorité. Aucun rapport n'est final sans la validation d'un professionnel de santé identifié. L'IA ne confirme jamais une tuberculose : toute suspicion doit être confirmée par un test biologique.",
  ),
  S(
    "Pas à pas : de la radiographie au rapport validé",
    "1 Nouvel examen : choisir ou créer le patient, importer l'image, renseigner le contexte clinique, cocher le consentement. 2 Contrôle qualité automatique : si l'image est insuffisante, refaire l'acquisition. 3 Analyse IA automatique : l'examen apparaît dans la file de travail avec sa priorité. 4 Poste de lecture : lire l'image, afficher la carte d'attention et les boîtes, consulter les scores. 5 Valider : Confirmer, Modifier ou Rejeter, avec votre conclusion et la conduite à tenir. 6 Rapport : le PDF est généré, téléchargeable, imprimable et vérifiable par QR code.",
    <ol className="list-decimal space-y-1 pl-5">
      <li><b>Nouvel examen</b> : choisir ou créer le patient, importer l'image (DICOM, PNG, JPEG), renseigner le contexte clinique, cocher le consentement.</li>
      <li><b>Contrôle qualité</b> automatique : si l'image est insuffisante, refaire l'acquisition en suivant le conseil affiché.</li>
      <li><b>Analyse IA</b> automatique : l'examen apparaît dans la file de travail avec sa priorité ; vous êtes notifié quand il est prêt.</li>
      <li><b>Poste de lecture</b> : zoom (molette), déplacement, fenêtrage, inversion, mesure ; carte d'attention avec réglage d'opacité ; boîtes de localisation ; comparaison avec un examen antérieur.</li>
      <li><b>Validation</b> : Confirmer, Modifier (anomalies, priorité, zone) ou Rejeter (motif), avec votre conclusion et la conduite à tenir.</li>
      <li><b>Rapport</b> : PDF généré automatiquement, téléchargeable, imprimable, envoyé vers Orthanc, vérifiable par QR code.</li>
    </ol>,
  ),
  S(
    "Comprendre les priorités",
    "Urgent : suspicion de pneumothorax, lecture immédiate. Prioritaire : suspicion de tuberculose (orienter vers un test de confirmation), de pneumonie ou d'épanchement. Non concluant : l'IA s'abstient, lecture humaine requise. Qualité insuffisante : nouvelle acquisition recommandée. Standard : aucune classe au-dessus du seuil ; ne signifie jamais normal, la validation reste requise.",
    <ul className="space-y-1">
      <li><b>Urgent</b> — suspicion de pneumothorax : lecture immédiate.</li>
      <li><b>Prioritaire</b> — suspicion de tuberculose (orienter vers un test de confirmation), de pneumonie ou d'épanchement.</li>
      <li><b>Non concluant</b> — l'IA s'abstient (incertitude élevée) : lecture humaine requise.</li>
      <li><b>Qualité insuffisante</b> — aucun score : nouvelle acquisition recommandée.</li>
      <li><b>Standard</b> — aucune classe au-dessus du seuil. <i>Ne signifie jamais « normal »</i> : la validation reste requise.</li>
    </ul>,
  ),
  S("Scores, seuils et confiance", "Un score est une probabilité calibrée entre 0 et 1. Il est comparé au seuil local de l'établissement ; au-dessus, l'anomalie est signalée. Le niveau de confiance dépend de l'incertitude du modèle. Chaque analyse mémorise la version du modèle et du seuil."),
  S("Carte d'attention", "La carte d'attention colore les zones qui ont le plus influencé le score d'une classe. Ce n'est pas le contour d'une lésion. Une attention située hors des poumons doit faire douter du résultat."),
  S("Lecture en aveugle (radiologue)", "Activez-la dans Mon profil. L'analyse IA reste masquée jusqu'à ce que vous saisissiez votre première impression, pour limiter le biais d'automatisation. Les deux lectures sont conservées."),
  S(
    "Limites de l'outil",
    "Les performances ne valent que pour les populations, appareils et incidences représentés dans la validation externe du modèle (voir la carte du modèle). Non validé chez l'enfant sauf mention contraire. Classes couvertes : tuberculose, pneumonie, opacité pulmonaire, épanchement pleural, pneumothorax, cardiomégalie. Les autres anomalies (masse, fracture, corps étranger) ne sont pas recherchées. Les photos de film sont des images secondaires moins fiables. Version de démonstration : les scores sont simulés.",
  ),
  S("Glossaire", "Abstention : l'IA déclare son analyse non fiable. CAD : lecture assistée par ordinateur. DICOM / Orthanc : norme des images médicales / serveur qui les reçoit. Edge : calcul sur le serveur du centre, sans cloud. Multi-label : plusieurs anomalies possibles sur une même image. Pseudonymisation : remplacement de l'identité par un code. Seuil local : valeur au-delà de laquelle une anomalie est signalée. Mode observation : nouveau modèle exécuté en parallèle sans être montré. RAG : recherche dans des documents validés, cités par l'assistant."),
  S("Support et signalement d'un problème", "Signalez tout problème à l'administrateur du centre ou au référent IA (équipe KcoMat). Pour une réponse incorrecte de l'assistant, utilisez le bouton Signaler sous la réponse."),
];

export default function Aide() {
  const [q, setQ] = useState("");
  const liste = useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? SECTIONS.filter((s) => (s.titre + " " + s.texte).toLowerCase().includes(t)) : SECTIONS;
  }, [q]);
  return (
    <div className="mx-auto max-w-4xl p-6">
      <TitrePage titre="Aide et limites d'utilisation" />
      <Alerte ton="priorite" titre="Outil d'aide à la décision">Le résultat de l'IA ne constitue pas un diagnostic. La conclusion engage le professionnel signataire.</Alerte>
      <div className="relative my-5">
        <Search size={16} className="absolute top-3 left-3 text-graphite-400" />
        <Input className="pl-9" placeholder="Rechercher dans l'aide" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher dans l'aide" />
      </div>
      <div className="space-y-4">
        {liste.map((s) => (
          <Carte key={s.titre} titre={s.titre}>
            <div className="text-sm leading-relaxed text-graphite-700">{s.contenu}</div>
          </Carte>
        ))}
        {liste.length === 0 && <p className="text-sm text-graphite-500">Aucun résultat.</p>}
      </div>
    </div>
  );
}
