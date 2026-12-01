import { useState, useEffect } from "react";
import { LocaleContext } from "@/lib/i18n";

type Locale = "zh" | "en";

export function LocaleProvider({ children }: { children: React.ReactNode }) {
  const [locale, setLocale] = useState<Locale>(() => {
    const stored = localStorage.getItem("locale");
    return stored === "en" || stored === "zh" ? stored : "zh";
  });

  useEffect(() => {
    localStorage.setItem("locale", locale);
  }, [locale]);

  return (
    <LocaleContext.Provider value={{ locale, setLocale }}>
      {children}
    </LocaleContext.Provider>
  );
}
