import { useEffect, useRef, useState } from "react";
import Lenis from "lenis";

const reducedMotion = () =>
  typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/**
 * Inertial smooth scrolling for the landing page. Exposes the page scroll progress (0..1) as the
 * `--scroll` CSS variable on the root element and as a callback for scroll-linked effects.
 * Does nothing under prefers-reduced-motion.
 */
export function useSmoothScroll(root: React.RefObject<HTMLElement>) {
  const lenisRef = useRef<Lenis | null>(null);

  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const setProgress = (y: number) => {
      const max = document.documentElement.scrollHeight - window.innerHeight;
      el.style.setProperty("--scroll", String(max > 0 ? Math.min(1, Math.max(0, y / max)) : 0));
      el.style.setProperty("--scroll-y", `${y}px`);
    };
    if (reducedMotion()) {
      const onScroll = () => setProgress(window.scrollY);
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
      return () => window.removeEventListener("scroll", onScroll);
    }

    const lenis = new Lenis({ duration: 1.15, smoothWheel: true });
    lenisRef.current = lenis;
    lenis.on("scroll", (l: Lenis) => setProgress(l.scroll));
    setProgress(window.scrollY);
    let raf = 0;
    const frame = (t: number) => {
      lenis.raf(t);
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      lenis.destroy();
      lenisRef.current = null;
    };
  }, [root]);

  return (target: string) => {
    const node = document.querySelector(target) as HTMLElement | null;
    if (!node) return;
    if (lenisRef.current) lenisRef.current.scrollTo(node, { offset: -72 });
    else node.scrollIntoView({ behavior: "smooth" });
  };
}

/** Adds `is-in` to every `[data-reveal]` element inside root as it enters the viewport. */
export function useReveal(root: React.RefObject<HTMLElement>) {
  useEffect(() => {
    const el = root.current;
    if (!el) return;
    const nodes = Array.from(el.querySelectorAll<HTMLElement>("[data-reveal]"));
    if (reducedMotion() || typeof IntersectionObserver === "undefined") {
      nodes.forEach((n) => n.classList.add("is-in"));
      return;
    }
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            (e.target as HTMLElement).classList.add("is-in");
            io.unobserve(e.target);
          }
        }
      },
      { threshold: 0.18, rootMargin: "0px 0px -6% 0px" },
    );
    nodes.forEach((n) => io.observe(n));
    return () => io.disconnect();
  }, [root]);
}

/** Counts from 0 to `to` once the element scrolls into view. */
export function useCountUp(to: number, durationMs = 1400) {
  const ref = useRef<HTMLSpanElement>(null);
  const [value, setValue] = useState(reducedMotion() ? to : 0);

  useEffect(() => {
    const el = ref.current;
    if (!el || reducedMotion()) {
      setValue(to);
      return;
    }
    let raf = 0;
    const io = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        io.disconnect();
        const start = performance.now();
        const tick = (now: number) => {
          const p = Math.min(1, (now - start) / durationMs);
          setValue(to * (1 - Math.pow(1 - p, 3)));
          if (p < 1) raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
      },
      { threshold: 0.6 },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      cancelAnimationFrame(raf);
    };
  }, [to, durationMs]);

  return { ref, value };
}
