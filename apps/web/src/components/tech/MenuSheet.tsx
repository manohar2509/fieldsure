import { useState } from "react";
import { LANGUAGES, type Copy, type Lang } from "../../core/copy";
import { setPrefs, type Prefs } from "../../core/prefs";
import { Sheet } from "../ui/Sheet";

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
  onSignOut,
  onClose,
}: {
  copy: Copy;
  language: Lang;
  prefs: Prefs;
  canChangeLanguage: boolean;
  onLanguage(language: Lang): void;
  onSignOut?(): void;
  onClose(): void;
}) {
  const [asking, setAsking] = useState(false);
  return (
    <Sheet title={copy.menu} closeLabel={copy.close} onClose={onClose}>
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
                onClick={() => onLanguage(lang)}
              >
                {copy.languageName[lang]}
              </button>
            ))}
          </div>
        </fieldset>
      )}
      <Switch
        label={copy.noisyPlace}
        checked={prefs.noisyPlace}
        onChange={(noisyPlace) => setPrefs({ noisyPlace })}
      />
      <Switch label={copy.sound} checked={prefs.sound} onChange={(sound) => setPrefs({ sound })} />
      <Switch
        label={copy.vibration}
        checked={prefs.vibration}
        onChange={(vibration) => setPrefs({ vibration })}
      />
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
