import clsx from "clsx";
import { Contrast, Hand, Maximize, Minus, Plus, RotateCcw, Ruler, Square, SunMedium } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from "react";
import { LIBELLE_CLASSE, score } from "../lib/format";
import type { Localisation } from "../lib/types";
import { useImageProtegee } from "../lib/useImage";

export type Outil = "deplacer" | "fenetrage" | "mesurer" | "zone";
export type Zone = { x1: number; y1: number; x2: number; y2: number };

interface Props {
  imageUrl: string;
  largeur: number;
  hauteur: number;
  carteUrl?: string | null;
  opaciteCarte?: number;
  boites?: Localisation[];
  zones?: Zone[];
  onZone?: (z: Zone) => void;
  zoneActive?: boolean;
  barre?: ReactNode;
  legende?: ReactNode;
  compact?: boolean;
}

interface Vue {
  z: number;
  x: number;
  y: number;
}

export default function Viewer({ imageUrl, largeur, hauteur, carteUrl, opaciteCarte = 0.5, boites = [], zones = [], onZone, zoneActive, barre, legende, compact }: Props) {
  const conteneur = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const source = useRef<ImageData | null>(null);
  const { src } = useImageProtegee(imageUrl);
  const carte = useImageProtegee(carteUrl ?? null);
  const [vue, setVue] = useState<Vue>({ z: 1, x: 0, y: 0 });
  const [outil, setOutil] = useState<Outil>("deplacer");
  const [niveau, setNiveau] = useState(128);
  const [fenetre, setFenetre] = useState(256);
  const [inverse, setInverse] = useState(false);
  const [mesure, setMesure] = useState<Zone | null>(null);
  const [brouillonZone, setBrouillonZone] = useState<Zone | null>(null);
  const glisser = useRef<{ px: number; py: number; vue: Vue; niveau: number; fenetre: number; ix: number; iy: number } | null>(null);

  const ajuster = useCallback(() => {
    const c = conteneur.current;
    if (!c) return;
    const z = Math.min(c.clientWidth / largeur, c.clientHeight / hauteur) * 0.98;
    setVue({ z, x: (c.clientWidth - largeur * z) / 2, y: (c.clientHeight - hauteur * z) / 2 });
  }, [largeur, hauteur]);

  useLayoutEffect(() => {
    ajuster();
    const ro = new ResizeObserver(ajuster);
    if (conteneur.current) ro.observe(conteneur.current);
    return () => ro.disconnect();
  }, [ajuster]);

  // Chargement des pixels une seule fois, puis fenêtrage par table de correspondance.
  useEffect(() => {
    if (!src) return;
    const img = new Image();
    img.onload = () => {
      const off = document.createElement("canvas");
      off.width = img.naturalWidth;
      off.height = img.naturalHeight;
      const ctx = off.getContext("2d", { willReadFrequently: true })!;
      ctx.drawImage(img, 0, 0);
      source.current = ctx.getImageData(0, 0, off.width, off.height);
      if (canvas.current) {
        canvas.current.width = off.width;
        canvas.current.height = off.height;
      }
      dessiner();
    };
    img.src = src;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src]);

  const raf = useRef(0);
  const dessiner = useCallback(() => {
    cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(() => {
      const s = source.current;
      const c = canvas.current;
      if (!s || !c) return;
      const lut = new Uint8ClampedArray(256);
      const bas = niveau - fenetre / 2;
      for (let i = 0; i < 256; i++) {
        let v = ((i - bas) / Math.max(1, fenetre)) * 255;
        v = Math.min(255, Math.max(0, v));
        lut[i] = inverse ? 255 - v : v;
      }
      const out = new ImageData(s.width, s.height);
      const a = s.data;
      const o = out.data;
      for (let p = 0; p < a.length; p += 4) {
        const v = lut[a[p]];
        o[p] = v;
        o[p + 1] = v;
        o[p + 2] = v;
        o[p + 3] = 255;
      }
      c.getContext("2d")!.putImageData(out, 0, 0);
    });
  }, [niveau, fenetre, inverse]);

  useEffect(() => {
    dessiner();
  }, [dessiner]);

  const versImage = (e: { clientX: number; clientY: number }) => {
    const r = conteneur.current!.getBoundingClientRect();
    return { ix: (e.clientX - r.left - vue.x) / vue.z, iy: (e.clientY - r.top - vue.y) / vue.z };
  };

  const outilEffectif: Outil = zoneActive ? "zone" : outil;

  const down = (e: RPointerEvent) => {
    (e.target as Element).setPointerCapture(e.pointerId);
    const { ix, iy } = versImage(e);
    glisser.current = { px: e.clientX, py: e.clientY, vue, niveau, fenetre, ix, iy };
    if (outilEffectif === "mesurer") setMesure({ x1: ix, y1: iy, x2: ix, y2: iy });
    if (outilEffectif === "zone") setBrouillonZone({ x1: ix, y1: iy, x2: ix, y2: iy });
  };
  const move = (e: RPointerEvent) => {
    const g = glisser.current;
    if (!g) return;
    const dx = e.clientX - g.px;
    const dy = e.clientY - g.py;
    if (outilEffectif === "deplacer") setVue({ ...g.vue, x: g.vue.x + dx, y: g.vue.y + dy });
    else if (outilEffectif === "fenetrage") {
      setFenetre(Math.max(2, Math.min(512, g.fenetre + dx)));
      setNiveau(Math.max(0, Math.min(255, g.niveau + dy)));
    } else {
      const { ix, iy } = versImage(e);
      if (outilEffectif === "mesurer") setMesure({ x1: g.ix, y1: g.iy, x2: ix, y2: iy });
      else setBrouillonZone({ x1: g.ix, y1: g.iy, x2: ix, y2: iy });
    }
  };
  const up = () => {
    if (outilEffectif === "zone" && brouillonZone && onZone) {
      const z = {
        x1: Math.round(Math.max(0, Math.min(brouillonZone.x1, brouillonZone.x2))),
        y1: Math.round(Math.max(0, Math.min(brouillonZone.y1, brouillonZone.y2))),
        x2: Math.round(Math.min(largeur, Math.max(brouillonZone.x1, brouillonZone.x2))),
        y2: Math.round(Math.min(hauteur, Math.max(brouillonZone.y1, brouillonZone.y2))),
      };
      if (z.x2 - z.x1 > 8 && z.y2 - z.y1 > 8) onZone(z);
    }
    setBrouillonZone(null);
    glisser.current = null;
  };
  const molette = (e: React.WheelEvent) => {
    const r = conteneur.current!.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const my = e.clientY - r.top;
    const f = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setVue((v) => {
      const z = Math.min(20, Math.max(0.05, v.z * f));
      return { z, x: mx - ((mx - v.x) * z) / v.z, y: my - ((my - v.y) * z) / v.z };
    });
  };
  const zoomer = (f: number) => {
    const c = conteneur.current!;
    const mx = c.clientWidth / 2;
    const my = c.clientHeight / 2;
    setVue((v) => {
      const z = Math.min(20, Math.max(0.05, v.z * f));
      return { z, x: mx - ((mx - v.x) * z) / v.z, y: my - ((my - v.y) * z) / v.z };
    });
  };
  const reinitialiser = () => {
    setNiveau(128);
    setFenetre(256);
    setInverse(false);
    setMesure(null);
    ajuster();
  };
  const pleinEcran = () => {
    const el = conteneur.current?.parentElement;
    if (!el) return;
    if (document.fullscreenElement) document.exitFullscreen();
    else el.requestFullscreen();
  };

  const longueur = mesure ? Math.hypot(mesure.x2 - mesure.x1, mesure.y2 - mesure.y1) : 0;
  const trait = 2 / vue.z;
  const police = 13 / vue.z;

  const BoutonOutil = ({ o, icone, label }: { o: Outil; icone: ReactNode; label: string }) => (
    <button
      type="button"
      onClick={() => setOutil(o)}
      title={label}
      aria-label={label}
      aria-pressed={outil === o}
      className={clsx("rounded p-1.5", outil === o && !zoneActive ? "bg-nuit-600 text-white" : "text-graphite-300 hover:bg-nuit-800 hover:text-white")}
    >
      {icone}
    </button>
  );

  return (
    <div className="flex h-full flex-col bg-nuit-950">
      <div className="flex flex-wrap items-center gap-1 border-b border-nuit-800 px-2 py-1.5 text-graphite-300">
        <BoutonOutil o="deplacer" icone={<Hand size={16} />} label="Déplacer" />
        <BoutonOutil o="fenetrage" icone={<SunMedium size={16} />} label="Fenêtrage (glisser : horizontal = largeur, vertical = niveau)" />
        <BoutonOutil o="mesurer" icone={<Ruler size={16} />} label="Mesurer" />
        <span className="mx-1 h-5 w-px bg-nuit-700" />
        <button type="button" className="rounded p-1.5 hover:bg-nuit-800 hover:text-white" onClick={() => zoomer(1.25)} title="Zoom avant" aria-label="Zoom avant"><Plus size={16} /></button>
        <button type="button" className="rounded p-1.5 hover:bg-nuit-800 hover:text-white" onClick={() => zoomer(0.8)} title="Zoom arrière" aria-label="Zoom arrière"><Minus size={16} /></button>
        <button
          type="button"
          onClick={() => setInverse((v) => !v)}
          aria-pressed={inverse}
          title="Inverser"
          aria-label="Inverser"
          className={clsx("rounded p-1.5", inverse ? "bg-nuit-600 text-white" : "hover:bg-nuit-800 hover:text-white")}
        >
          <Contrast size={16} />
        </button>
        <button type="button" className="rounded p-1.5 hover:bg-nuit-800 hover:text-white" onClick={reinitialiser} title="Réinitialiser" aria-label="Réinitialiser"><RotateCcw size={16} /></button>
        {!compact && (
          <button type="button" className="rounded p-1.5 hover:bg-nuit-800 hover:text-white" onClick={pleinEcran} title="Plein écran" aria-label="Plein écran"><Maximize size={16} /></button>
        )}
        <span className="ml-1 text-[11px] tabular text-graphite-400">
          N {Math.round(niveau)} · L {Math.round(fenetre)} · {Math.round(vue.z * 100)} %
        </span>
        {zoneActive && (
          <span className="ml-2 flex items-center gap-1 rounded bg-bleu-700 px-2 py-0.5 text-xs text-white"><Square size={12} /> Dessinez une zone</span>
        )}
        <div className="ml-auto flex items-center gap-2">{barre}</div>
      </div>
      <div
        ref={conteneur}
        className={clsx("relative min-h-0 flex-1 touch-none overflow-hidden select-none", outilEffectif === "deplacer" ? "cursor-grab active:cursor-grabbing" : "cursor-crosshair")}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onWheel={molette}
        onDoubleClick={ajuster}
      >
        <div
          className="absolute top-0 left-0 origin-top-left"
          style={{ width: largeur, height: hauteur, transform: `translate(${vue.x}px, ${vue.y}px) scale(${vue.z})` }}
        >
          <canvas ref={canvas} className="block h-full w-full" style={{ imageRendering: vue.z > 2 ? "pixelated" : "auto" }} />
          {carte.src && (
            <img src={carte.src} alt="" className="pointer-events-none absolute inset-0 h-full w-full" style={{ opacity: opaciteCarte }} />
          )}
          <svg className="pointer-events-none absolute inset-0 h-full w-full" viewBox={`0 0 ${largeur} ${hauteur}`}>
            {boites.map((b, i) => (
              <g key={i}>
                <rect x={b.boite[0]} y={b.boite[1]} width={b.boite[2] - b.boite[0]} height={b.boite[3] - b.boite[1]} fill="none" stroke="#e07a45" strokeWidth={trait} strokeDasharray={`${6 / vue.z} ${4 / vue.z}`} />
                <text x={b.boite[0]} y={b.boite[1] - 4 / vue.z} fill="#f0a27a" fontSize={police} fontWeight={600}>
                  {LIBELLE_CLASSE[b.classe] ?? b.classe} {score(b.confiance)}
                </text>
              </g>
            ))}
            {[...zones, ...(brouillonZone ? [brouillonZone] : [])].map((z, i) => (
              <rect key={`z${i}`} x={Math.min(z.x1, z.x2)} y={Math.min(z.y1, z.y2)} width={Math.abs(z.x2 - z.x1)} height={Math.abs(z.y2 - z.y1)} fill="rgba(42,98,196,0.12)" stroke="#6b9be6" strokeWidth={trait} />
            ))}
            {mesure && longueur > 0 && (
              <g>
                <line x1={mesure.x1} y1={mesure.y1} x2={mesure.x2} y2={mesure.y2} stroke="#facc15" strokeWidth={trait} />
                <text x={mesure.x2 + 6 / vue.z} y={mesure.y2} fill="#facc15" fontSize={police}>
                  {Math.round(longueur)} px
                </text>
              </g>
            )}
          </svg>
        </div>
        {legende && <div className="pointer-events-none absolute bottom-2 left-2 text-[11px] text-graphite-300">{legende}</div>}
      </div>
    </div>
  );
}
