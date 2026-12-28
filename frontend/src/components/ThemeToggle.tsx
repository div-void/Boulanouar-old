import { Moon, Sun } from "lucide-react";
import { useTheme } from "../contexts/ThemeContext";
import { useI18n } from "../contexts/I18nContext";

export function ThemeToggle() {
  const { resolved, setTheme } = useTheme();
  const { t } = useI18n();
  return (
    <button
      type="button"
      className="focus-ring rounded-md border border-line bg-card p-2 text-muted hover:text-heading"
      aria-label={t("common.toggleTheme")}
      title={t("common.toggleTheme")}
      onClick={() => setTheme(resolved === "dark" ? "light" : "dark")}
    >
      {resolved === "dark" ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
    </button>
  );
}
