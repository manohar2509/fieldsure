import { useState } from "react";
import {
  hasScriptChoice,
  LANGUAGES,
  LANGUAGE_TAGS,
  langAttr,
  type Copy,
  type Lang,
} from "../../core/copy";
import { setPrefs, type Prefs } from "../../core/prefs";
import { Sheet } from "../ui/Sheet";

// iOS Safari has no vibrate API, so a vibration switch there would do nothing.
const canVibrate = () =>
  typeof navigator !== "undefined" && typeof navigator.vibrate === "function";

function Switch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange(value: boolean): void;
}) {
  return (
    <label className="switch">
      <span>{label}</span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
    </label>
  );
}

// Language, microphone mode, cues, theme and sign out. Settings a technician changes rarely, so
// they live here and not on the job screen. Signing out asks first.
export function MenuSheet({
  copy,
  language,
  prefs,
  canChangeLanguage,
  onLanguage,
  languageSaving = false,
  onSignOut,
  onClose,
}: {
  copy: Copy;
  language: Lang;
  prefs: Prefs;
  canChangeLanguage: boolean;
  languageSaving?: boolean;
  onLanguage(language: Lang): Promise<void>;
  onSignOut?(): void;
  onClose(): void;
}) {
  const [pending, setSaving] = useState(false);
  const saving = languageSaving || pending;
  const [outcome, setOutcome] = useState<"saved" | "failed" | null>(null);
  const [asking, setAsking] = useState(false);
  return (
    <Sheet title={copy.settings} closeLabel={copy.close} onClose={onClose}>
      {canChangeLanguage && (
        <fieldset>
          <legend>{copy.language}</legend>
          <div className="choice-row">
            {LANGUAGES.map((lang) => (
              <button
                key={lang}
                type="button"
                className={lang === language ? "primary-choice" : undefined}
                aria-pressed={lang === language}
                lang={LANGUAGE_TAGS[lang]}
                disabled={saving}
                onClick={async () => {
                  setSaving(true);
                  setOutcome(null);
                  try {
                    await onLanguage(lang);
                    setOutcome("saved");
                  } catch {
                    setOutcome("failed");
                  } finally {
                    setSaving(false);
                  }
                }}
              >
                {copy.languageName[lang]}
              </button>
            ))}
          </div>
          <p className="muted">{copy.job.languageNote}</p>
          <p className="muted">{copy.languageRenew}</p>
          {saving && <p role="status">{copy.savingLanguage}</p>}
          {outcome === "saved" && <p role="status">{copy.savedLanguage}</p>}
          {outcome === "failed" && <p role="alert">{copy.languageFailed}</p>}
        </fieldset>
      )}
      {hasScriptChoice(language) && (
        <fieldset>
          <legend>{copy.scriptTitle}</legend>
          <div className="choice-row">
            {(["native", "roman"] as const).map((script) => (
              <button
                key={script}
                type="button"
                aria-pressed={prefs.script === script}
                lang={langAttr(language, script)}
                onClick={() => setPrefs({ script })}
              >
                {script === "native" ? copy.scriptNative : copy.scriptRoman}
              </button>
            ))}
          </div>
          <p className="muted">{copy.scriptNote}</p>
        </fieldset>
      )}
      <fieldset>
        <legend>{copy.microphoneMode}</legend>
        <div className="choice-row">
          <button
            type="button"
            aria-pressed={prefs.micMode === "listening"}
            onClick={() => setPrefs({ micMode: "listening" })}
          >
            {copy.handsFree}
          </button>
          <button
            type="button"
            aria-pressed={prefs.micMode === "ptt"}
            onClick={() => setPrefs({ micMode: "ptt" })}
          >
            {copy.pushToTalk}
          </button>
        </div>
        <p className="muted">{copy.handsFreeHint}</p>
      </fieldset>
      <p className="muted device-note">{copy.job.deviceNote}</p>
      <Switch label={copy.sound} checked={prefs.sound} onChange={(sound) => setPrefs({ sound })} />
      {canVibrate() && (
        <Switch
          label={copy.job.vibrationAndroid}
          checked={prefs.vibration}
          onChange={(vibration) => setPrefs({ vibration })}
        />
      )}
      <Switch
        label={copy.brightSun}
        checked={prefs.brightSun}
        onChange={(brightSun) => setPrefs({ brightSun })}
      />
      {onSignOut &&
        (asking ? (
          <div className="banner" role="alertdialog" aria-label={copy.signOutAsk}>
            <p>{copy.signOutAsk}</p>
            <div className="row">
              <button type="button" className="stop" onClick={onSignOut}>
                {copy.signOutYes}
              </button>
              <button type="button" onClick={() => setAsking(false)}>
                {copy.keep}
              </button>
            </div>
          </div>
        ) : (
          <button type="button" onClick={() => setAsking(true)}>
            {copy.signOut}
          </button>
        ))}
    </Sheet>
  );
}
