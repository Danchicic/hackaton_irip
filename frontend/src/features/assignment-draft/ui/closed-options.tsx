import { Fragment } from "react";

/**
 * Варианты закрытого вопроса, верный — зелёным:
 * `inline` — «200 · **201** · 204» (экран 4), `summary` — «Варианты: … · верный: **201**» (6а).
 */
export function ClosedOptions({
  options,
  correct,
  variant = "inline",
}: {
  options: readonly string[] | null;
  correct: number | null;
  variant?: "inline" | "summary";
}) {
  if (!options?.length) return null;
  const right = <span className="font-semibold text-success">{correct !== null ? options[correct] : "—"}</span>;

  if (variant === "summary") {
    return (
      <div className="mt-0.5 text-[13px] text-muted-foreground">
        Варианты: {options.join(", ")} · верный: {right}
      </div>
    );
  }
  return (
    <div className="mt-1 text-[13px] text-muted-foreground">
      {options.map((option, index) => (
        <Fragment key={index}>
          {index > 0 && " · "}
          {index === correct ? (
            <span className="font-semibold text-success">
              {option}
              <span className="sr-only"> (верный)</span>
            </span>
          ) : (
            option
          )}
        </Fragment>
      ))}
    </div>
  );
}
