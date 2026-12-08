import { useEffect, useState } from "react";
import { api } from "./api";

/** Charge une image protégée par la session et renvoie une URL locale (blob). */
export function useImageProtegee(url: string | null): { src: string | null; erreur: boolean } {
  const [src, setSrc] = useState<string | null>(null);
  const [erreur, setErreur] = useState(false);
  useEffect(() => {
    setSrc(null);
    setErreur(false);
    if (!url) return;
    let actif = true;
    let objet: string | null = null;
    api
      .blob(url)
      .then((b) => {
        if (!actif) return;
        objet = URL.createObjectURL(b);
        setSrc(objet);
      })
      .catch(() => actif && setErreur(true));
    return () => {
      actif = false;
      if (objet) URL.revokeObjectURL(objet);
    };
  }, [url]);
  return { src, erreur };
}
