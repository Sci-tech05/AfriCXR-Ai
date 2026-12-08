"""Sérialisation des entités vers l'API, en appliquant les droits de lecture (§2.1)."""
from datetime import date, datetime, timezone
from typing import Any

from .models import (
    CLINICAL_ROLES,
    Analyse,
    ControleQualite,
    Examen,
    Patient,
    Rapport,
    Utilisateur,
    Validation,
)
from .security import decrypt_identity, has_role


def age(date_naissance: str | None) -> int | None:
    if not date_naissance:
        return None
    try:
        d = date.fromisoformat(date_naissance)
    except ValueError:
        return None
    today = date.today()
    return today.year - d.year - ((today.month, today.day) < (d.month, d.day))


def peut_voir_identite(user: Utilisateur) -> bool:
    return has_role(user, *CLINICAL_ROLES)


def user_court(u: Utilisateur | None) -> dict | None:
    if u is None:
        return None
    return {"id": u.id, "nom": u.nom, "fonction": u.fonction}


def user_complet(u: Utilisateur) -> dict:
    return {
        "id": u.id,
        "identifiant": u.identifiant,
        "nom": u.nom,
        "fonction": u.fonction,
        "roles": u.roles,
        "actif": u.actif,
        "signature": u.signature,
        "preferences": u.preferences or {},
        "totp_actif": u.totp_actif,
        "doit_changer_mdp": u.doit_changer_mdp,
        "verrouille": bool(u.verrouille_jusqua and u.verrouille_jusqua.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)),
        "etablissement_id": u.etablissement_id,
    }


def patient_dict(p: Patient, user: Utilisateur, dernier_examen: datetime | None = None) -> dict:
    d: dict[str, Any] = {
        "id": p.id,
        "pseudonyme": p.pseudonyme,
        "sexe": p.sexe,
        "age": age(p.date_naissance),
        "antecedents": p.antecedents or {},
        "dernier_examen": dernier_examen,
    }
    if peut_voir_identite(user):
        ident = decrypt_identity(p.identite_chiffree)
        d["identite"] = ident
        d["date_naissance"] = p.date_naissance
    return d


def qc_dict(q: ControleQualite) -> dict:
    return {
        "id": q.id,
        "verdict": q.verdict,
        "score": q.score,
        "defauts": q.defauts,
        "modele": q.modele,
        "force": q.force,
        "motif_force": q.motif_force,
        "cree_le": q.cree_le,
    }


def analyse_dict(a: Analyse) -> dict:
    r = a.resultats or {}
    return {
        "id": a.id,
        "modele": {"nom": a.modele_nom, "version": a.modele_version},
        "resultats": r.get("resultats", []),
        "localisations": r.get("localisations", []),
        "classes_carte": sorted((r.get("explications") or {}).keys()),
        "incertitude": a.incertitude,
        "abstention": a.abstention,
        "seuils": a.seuils,
        "au_dessus": a.au_dessus,
        "priorite": a.priorite,
        "regle": a.regle,
        "message": a.message,
        "confiance": a.confiance,
        "duree_ms": a.duree_ms,
        "forcee": a.forcee,
        "cree_le": a.cree_le,
    }


def validation_dict(v: Validation) -> dict:
    return {
        "id": v.id,
        "analyse_id": v.analyse_id,
        "decision": v.decision,
        "corrections": v.corrections,
        "conclusion": v.conclusion,
        "conduite": v.conduite,
        "motif_rejet": v.motif_rejet,
        "valideur": user_court(v.valideur),
        "version": v.version,
        "lecture_aveugle": v.lecture_aveugle,
        "cree_le": v.cree_le,
    }


def rapport_dict(r: Rapport) -> dict:
    return {
        "id": r.id,
        "version": r.version,
        "statut": r.statut,
        "code": r.code,
        "empreinte_contenu": r.empreinte_contenu,
        "empreinte_fichier": r.empreinte_fichier,
        "envoye_orthanc": r.envoye_orthanc,
        "nom_fichier": f"AfriCXR_{{numero}}_v{r.version}.pdf",
        "cree_le": r.cree_le,
    }


def _attente_minutes(ex: Examen) -> int | None:
    if ex.statut in ("valide", "modifie", "rejete", "annule"):
        if ex.valide_le:
            return int((ex.valide_le - ex.cree_le).total_seconds() // 60)
        return None
    c = ex.cree_le if ex.cree_le.tzinfo else ex.cree_le.replace(tzinfo=timezone.utc)
    return int((datetime.now(timezone.utc) - c).total_seconds() // 60)


def examen_resume(ex: Examen, user: Utilisateur) -> dict:
    derniere = ex.analyses[-1] if ex.analyses else None
    qc = ex.controles[-1] if ex.controles else None
    scores = {}
    if derniere and not derniere.abstention:
        scores = {r["classe"]: r["score"] for r in (derniere.resultats or {}).get("resultats", [])}
    d = {
        "id": ex.id,
        "numero": ex.numero,
        "date": ex.date,
        "cree_le": ex.cree_le,
        "statut": ex.statut,
        "priorite": ex.priorite,
        "message": derniere.message if derniere else (
            "Nouvelle acquisition recommandée" if ex.statut == "qualite_insuffisante"
            else "Lecture humaine (sans analyse IA)" if ex.statut == "a_valider" else None),
        "patient": {
            "id": ex.patient.id,
            "pseudonyme": ex.patient.pseudonyme,
            "sexe": ex.patient.sexe,
            "age": age(ex.patient.date_naissance),
        },
        "scores": scores,
        "au_dessus": derniere.au_dessus if derniere else [],
        "qualite": qc.verdict if qc else None,
        "attente_min": _attente_minutes(ex),
        "assigne": user_court(ex.assigne),
        "appareil": ex.appareil,
        "a_rapport": bool(ex.rapports),
        "rapport_version": ex.rapports[-1].version if ex.rapports else None,
    }
    return d


def examen_detail(ex: Examen, user: Utilisateur, masque_aveugle: bool, lecture_perso: dict | None) -> dict:
    d = examen_resume(ex, user)
    d.update(
        {
            "patient": patient_dict(ex.patient, user),
            "incidence": ex.incidence,
            "position": ex.position,
            "source": ex.source,
            "image_secondaire": ex.image_secondaire,
            "contexte": ex.contexte or {},
            "consentement": ex.consentement,
            "consentement_recherche": ex.consentement_recherche,
            "largeur": ex.largeur,
            "hauteur": ex.hauteur,
            "motif_annulation": ex.motif_annulation,
            "analyse_forcee": ex.analyse_forcee,
            "motif_force": ex.motif_force,
            "controles": [qc_dict(q) for q in ex.controles],
            "masque_aveugle": masque_aveugle,
            "lecture_aveugle": lecture_perso,
            "analyses": [] if masque_aveugle else [analyse_dict(a) for a in ex.analyses],
            "validations": [validation_dict(v) for v in ex.validations],
            "rapports": [{**rapport_dict(r), "nom_fichier": f"AfriCXR_{ex.numero}_v{r.version}.pdf"} for r in ex.rapports],
            "autres_examens": [
                {"id": o.id, "numero": o.numero, "date": o.date, "statut": o.statut}
                for o in ex.patient.examens
                if o.id != ex.id and o.image_path and o.statut != "annule"
            ],
        }
    )
    if masque_aveugle:
        d["scores"] = {}
        d["au_dessus"] = []
        d["message"] = None
        d["priorite"] = None if ex.priorite not in ("qualite_insuffisante",) else ex.priorite
    return d
