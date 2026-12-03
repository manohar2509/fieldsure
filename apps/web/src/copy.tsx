// The language of the signed-in user, and the words for it, available to every screen below.

import { createContext, useContext, type ReactNode } from "react";
import { asLang, copyFor, LANG_ATTR, type Copy, type Lang } from "./core/copy";

const LangContext = createContext<Lang>("en");

export function CopyProvider({ language, children }: { language: string; children: ReactNode }) {
  const lang = asLang(language);
  // `lang` on the wrapper tells screen readers and font selection which language the words are.
  return (
    <LangContext.Provider value={lang}>
      <div lang={LANG_ATTR[lang]} className="lang-root">
        {children}
      </div>
    </LangContext.Provider>
  );
}

export function useLang(): Lang {
  return useContext(LangContext);
}

export function useCopy(): Copy {
  return copyFor(useLang());
}
