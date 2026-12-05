import { useState } from "react";
import {
  hasScriptChoice,
  LANGUAGES,
  LANGUAGE_LABELS,
  LANGUAGE_TAGS,
  langAttr,
  type Copy,
  type Lang,
} from "../core/copy";
import { setPrefs } from "../core/prefs";
import { ActionBar } from "./tech/ActionBar";
import { Icon } from "./ui/Icon";

type Step = "language" | "script" | "mic" | "micRefused" | "practice";

// The question is asked in all three languages, because a person who cannot read one of them
// cannot answer it in that one.
const CHOOSE_LANGUAGE = "भाषा चुनें · భాష ఎంచుకోండి · Choose language";

async function askForMicrophone(): Promise<boolean> {
  try {
    const stream = await navigator.mediaDevices?.getUserMedia({ audio: true });
    stream?.getTracks().forEach((track) => track.stop());
    return !!stream;
  } catch {
    return false;
  }
}

// The first time a technician signs in: choose a language, allow the microphone (with the steps to
// fix it if refused), and practise the confirm words once. The practice is on this phone only and
// never calls the server.
export function FirstRun({
  name,
  copy,
  onLanguage,
  languageSaving = false,
  onDone,
}: {
  name: string;
  copy: Copy;
  languageSaving?: boolean;
  onLanguage(language: Lang): void | Promise<void>;
  onDone(): void;
}) {
  const [step, setStep] = useState<Step>("language");
  const [pending, setSaving] = useState(false);
  const saving = languageSaving || pending;
  const [error, setError] = useState(false);
  const [practice, setPractice] = useState<0 | 1 | 2>(0);
  const [languageChosen, setLanguageChosen] = useState<Lang>("en");

  async function allow() {
    setStep((await askForMicrophone()) ? "practice" : "micRefused");
  }

  const stepNumber = step === "language" || step === "script" ? 1 : step === "practice" ? 3 : 2;
  return (
    <>
      <div className="tech-scroll first-run">
        <p className="step-count">{copy.job.stepOf(stepNumber, 3)}</p>
        {step === "language" && (
          <>
            <h1>{copy.welcome(name)}</h1>
            <h2 lang="en">{CHOOSE_LANGUAGE}</h2>
            <div className="choice-row">
              {LANGUAGES.map((lang) => (
                <button
                  key={lang}
                  type="button"
                  className="primary"
                  lang={LANGUAGE_TAGS[lang]}
                  disabled={saving}
                  onClick={async () => {
                    setSaving(true);
                    setError(false);
                    try {
                      await onLanguage(lang);
                      setLanguageChosen(lang);
                      setStep(hasScriptChoice(lang) ? "script" : "mic");
                    } catch {
                      setError(true);
                    } finally {
                      setSaving(false);
                    }
                  }}
                >
                  {LANGUAGE_LABELS[lang]}
                </button>
              ))}
            </div>
            {saving && <p role="status">{copy.savingLanguage}</p>}
            {error && <p role="alert">{copy.languageFailed}</p>}
          </>
        )}
        {step === "script" && (
          <>
            <h2>{copy.chooseScript}</h2>
            <div className="choice-row">
              {(["native", "roman"] as const).map((script) => (
                <button
                  key={script}
                  type="button"
                  className="primary"
                  lang={langAttr(languageChosen, script)}
                  onClick={() => {
                    setPrefs({ script });
                    setStep("mic");
                  }}
                >
                  {script === "native" ? copy.scriptNative : copy.scriptRoman}
                </button>
              ))}
            </div>
            <p className="muted">{copy.scriptNote}</p>
          </>
        )}
        {step === "mic" && (
          <div className="first-run-hero">
            <span className="hero-badge" aria-hidden="true">
              <Icon name="mic" size={40} />
            </span>
            <h2>{copy.micTitle}</h2>
            <p>{copy.micBody}</p>
          </div>
        )}
        {step === "micRefused" && (
          <div className="first-run-hero refused">
            <span className="hero-badge" aria-hidden="true">
              <Icon name="mic" size={40} />
            </span>
            <h2 role="alert">{copy.micRefused}</h2>
            <ol>
              {copy.micSteps.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ol>
          </div>
        )}
        {step === "practice" && (
          <>
            <h2>{copy.practiceTitle}</h2>
            <p className="example">{copy.practiceSay}</p>
            {practice >= 1 && (
              <>
                <ul className="basket">
                  <li className="basket-line">
                    <span className="basket-qty">1</span>
                    <span className="basket-body">
                      <strong>{copy.practiceBasket}</strong>
                    </span>
                  </li>
                </ul>
                <p>{copy.practiceThen}</p>
                <p className={`phrase-chip phrase ${practice >= 2 ? "lit" : ""}`}>
                  <strong>&ldquo;{copy.phrase}&rdquo;</strong>
                </p>
              </>
            )}
            {practice >= 2 && <p role="status">{copy.practiceDone}</p>}
          </>
        )}
      </div>
      <ActionBar>
        {step === "mic" && (
          <button type="button" className="primary go" onClick={() => void allow()}>
            {copy.micButton}
          </button>
        )}
        {step === "micRefused" && (
          <>
            <button type="button" className="primary go" onClick={() => void allow()}>
              {copy.tryAgain}
            </button>
            <button type="button" onClick={onDone}>
              {copy.skip}
            </button>
          </>
        )}
        {step === "practice" && (
          <>
            {practice < 2 ? (
              <button
                type="button"
                className="primary go"
                onClick={() => setPractice((p) => (p === 0 ? 1 : 2))}
              >
                {copy.practiceTap}
              </button>
            ) : (
              <button type="button" className="primary go" onClick={onDone}>
                {copy.finish}
              </button>
            )}
            {practice < 2 && (
              <button type="button" onClick={onDone}>
                {copy.skip}
              </button>
            )}
          </>
        )}
      </ActionBar>
    </>
  );
}
