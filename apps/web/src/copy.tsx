// The language of the signed-in user, the script the screens are written in, and the words for
// them, available to every screen below.

import { createContext, useContext, type ReactNode } from "react";
import { asLang, copyFor, langAttr, type Copy, type Lang, type Script } from "./core/copy";
import { usePrefs } from "./core/prefs";

interface CopyState {
  lang: Lang;
  script: Script;
}

const CopyContext = createContext<CopyState>({ lang: "en", script: "roman" });

// Native script is complete for the technician screens only. The manager and Ops screens keep the
// Roman words until they have native sets of their own, so a screen never mixes the two.
export type CopyRole = "technician" | "manager" | "ops";

export function scriptFor(role: CopyRole | undefined, chosen: Script): Script {
  return role === "technician" ? chosen : "roman";
}

export function CopyProvider({
  language,
  role,
  children,
}: {
  language: string;
  role?: CopyRole;
  children: ReactNode;
}) {
  const lang = asLang(language);
  const script = scriptFor(role, usePrefs().script);
  // `lang` on the wrapper tells screen readers and font selection which language the words are.
  return (
    <CopyContext.Provider value={{ lang, script }}>
      <div lang={langAttr(lang, script)} className="lang-root">
        {children}
      </div>
    </CopyContext.Provider>
  );
}

export function useLang(): Lang {
  return useContext(CopyContext).lang;
}

export function useScript(): Script {
  return useContext(CopyContext).script;
}

export function useCopy(): Copy {
  const { lang, script } = useContext(CopyContext);
  return copyFor(lang, script);
}
