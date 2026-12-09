import { Moon, Sun } from "lucide-react";
import { useTheme } from "../utils/theme";

export function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const isDark = theme === "dark";

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
      title={isDark ? "Light mode" : "Dark mode"}
      className="focus-ring inline-flex items-center justify-center min-h-[36px] min-w-[36px] md:min-h-[32px] md:min-w-[32px] transition-colors duration-150"
      style={{
        backgroundColor: "var(--bg-surface)",
        color: "var(--text-secondary)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-control)",
      }}
    >
      {isDark ? <Sun size={16} /> : <Moon size={16} />}
    </button>
  );
}
