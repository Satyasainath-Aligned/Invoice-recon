import { useRef } from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";

/** Animated day/night pill. Clicking it makes the new theme bleed out from the pill across the screen. */
export function ThemeToggle() {
  const { theme, toggleTheme } = useTheme();
  const ref = useRef<HTMLButtonElement>(null);
  const dark = theme === "dark";

  const onClick = () => {
    const rect = ref.current?.getBoundingClientRect();
    toggleTheme(rect ? { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 } : undefined);
  };

  return (
    <button
      ref={ref}
      type="button"
      role="switch"
      aria-checked={dark}
      aria-label={dark ? "Switch to light mode" : "Switch to dark mode"}
      title={dark ? "Switch to light mode" : "Switch to dark mode"}
      className={`theme-pill ${dark ? "is-dark" : "is-light"}`}
      onClick={onClick}
    >
      <span className="theme-pill-stars" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span className="theme-pill-icon sun" aria-hidden="true">
        <Sun size={13} />
      </span>
      <span className="theme-pill-icon moon" aria-hidden="true">
        <Moon size={13} />
      </span>
      <span className="theme-pill-thumb" aria-hidden="true" />
    </button>
  );
}
