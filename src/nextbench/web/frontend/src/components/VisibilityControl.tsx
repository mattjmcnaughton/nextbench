import type { ProfileSettings, Visibility } from "../lib/api";

const LEVELS: { value: Visibility; label: string; detail: string }[] = [
  { value: "private", label: "Private", detail: "Only you. Not on your profile." },
  { value: "summary", label: "Summary", detail: "Name, stage, summary and repository link." },
  {
    value: "full",
    label: "Full",
    detail: "Summary, plus direction, open next steps and steps done in the last 30 days.",
  },
];

/** How much of one project the public profile shows. Saved with the project. */
export function VisibilityControl({
  name,
  value,
  onChange,
  profile,
}: {
  name: string;
  value: Visibility;
  onChange: (value: Visibility) => void;
  profile: Partial<ProfileSettings>;
}) {
  return (
    <fieldset className="pp-visibility">
      <legend>On your public profile</legend>
      <div className="pp-levels">
        {LEVELS.map((level) => (
          <label key={level.value} className={value === level.value ? "pp-level on" : "pp-level"}>
            <input
              type="radio"
              name={name}
              value={level.value}
              checked={value === level.value}
              onChange={() => onChange(level.value)}
            />
            <span>
              <strong>{level.label}</strong>
              <span>{level.detail}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="helper">
        {!profile.handle
          ? "Set up your public profile in Settings before anything can be seen."
          : !profile.profile_public
            ? "Your profile is off, so nothing is visible yet. This choice is kept for when you turn it on."
            : value === "private"
              ? "Notes and weekly goals are never shown publicly."
              : `Changes show on /@${profile.handle} as soon as you save. Notes and weekly goals are never shown.`}
      </p>
    </fieldset>
  );
}
