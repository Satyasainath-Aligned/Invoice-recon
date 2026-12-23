import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";

export type Theme = "light" | "dark";

/** Screen position (px) the theme change spreads out from, normally the centre of the toggle pill. */
export interface ThemeOrigin {
  x: number;
  y: number;
}

const STORAGE_KEY = "reconflow_theme";
const BLEED_MS = 1250;

interface ThemeContextValue {
  theme: Theme;
  toggleTheme: (origin?: ThemeOrigin) => void;
  setTheme: (theme: Theme) => void;
}

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

/** Saved choice first, then the operating system preference, then light. */
function resolveInitialTheme(): Theme {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // storage can be blocked; fall through to the system preference
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function paint(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.style.colorScheme = theme;
}

/**
 * One organic "venom" blob outline: a ring of points whose radius wobbles and sprouts tendrils.
 * `progress` runs 0..1; the shape keeps flowing while it grows, so the edge crawls instead of
 * being a clean circle.
 */
function venomPolygon(origin: ThemeOrigin, maxRadius: number, progress: number): string {
  const points = 96;
  const eased = 1 - Math.pow(1 - progress, 3); // fast burst, slow settle
  const base = maxRadius * eased;
  const flow = progress * 5.5;
  const grip = Math.sin(Math.min(1, progress * 1.15) * Math.PI); // wobble fades out so the end fully covers
  const out: string[] = [];
  for (let i = 0; i < points; i++) {
    const a = (i / points) * Math.PI * 2;
    const wobble =
      0.1 * Math.sin(3 * a + flow) + 0.07 * Math.sin(5 * a - flow * 1.3) + 0.045 * Math.sin(11 * a + flow * 0.7);
    const tendril = Math.pow(Math.max(0, Math.sin(7 * a + 1.3 + flow * 0.6)), 4) * 0.32;
    const drip = Math.pow(Math.max(0, Math.sin(3 * a - 0.4 + flow * 0.4)), 6) * 0.22;
    const r = base * (1 + grip * (wobble + tendril + drip));
    out.push(`${(origin.x + Math.cos(a) * r).toFixed(1)}px ${(origin.y + Math.sin(a) * r).toFixed(1)}px`);
  }
  return `polygon(${out.join(",")})`;
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<Theme>(resolveInitialTheme);
  const active = useRef<{ skipTransition: () => void } | null>(null);

  useEffect(() => {
    paint(theme);
  }, [theme]);

  const persist = useCallback((next: Theme) => {
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // not persisting is acceptable; the choice still applies for this session
    }
  }, []);

  const setTheme = useCallback(
    (next: Theme) => {
      setThemeState(next);
      persist(next);
    },
    [persist]
  );

  const toggleTheme = useCallback(
    (origin?: ThemeOrigin) => {
      // The DOM attribute is the source of truth, so a fast double-click can never act on a stale value.
      const current: Theme = document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
      const next: Theme = current === "dark" ? "light" : "dark";
      const startViewTransition = (
        document as Document & {
          startViewTransition?: (cb: () => void) => {
            ready: Promise<void>;
            finished: Promise<void>;
            skipTransition: () => void;
          };
        }
      ).startViewTransition?.bind(document);
      const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

      // A click while a bleed is still running ends it instantly and applies the new theme at once.
      active.current?.skipTransition();
      active.current = null;

      if (!startViewTransition || reduceMotion || !origin) {
        paint(next);
        setTheme(next);
        return;
      }

      persist(next);
      const transition = startViewTransition(() => {
        flushSync(() => setThemeState(next));
        paint(next);
      });
      active.current = transition;
      const maxRadius =
        Math.hypot(Math.max(origin.x, window.innerWidth - origin.x), Math.max(origin.y, window.innerHeight - origin.y)) *
        1.08;
      transition.ready
        .then(() => {
          const frames = 48;
          const keyframes = Array.from({ length: frames + 1 }, (_, i) => ({
            clipPath: venomPolygon(origin, maxRadius, i / frames),
            offset: i / frames,
          }));
          document.documentElement.animate(keyframes, {
            duration: BLEED_MS,
            easing: "linear",
            fill: "forwards",
            pseudoElement: "::view-transition-new(root)",
          });
        })
        .catch(() => {
          // the transition was skipped; the theme is already applied
        });
      transition.finished.finally(() => {
        if (active.current === transition) active.current = null;
      });
    },
    [setTheme, persist]
  );

  const value = useMemo(() => ({ theme, toggleTheme, setTheme }), [theme, toggleTheme, setTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within ThemeProvider");
  return ctx;
}
