import type { ButtonHTMLAttributes, ReactNode } from "react";
import type { Tone } from "../../format";
import { cx } from "../../lib";

const TONES: Record<Tone, string> = {
  good: "bg-good-tint text-good",
  warn: "bg-warn-tint text-warn",
  bad: "bg-bad-tint text-bad",
  info: "bg-info-tint text-info",
  neutral: "bg-tint text-muted",
};

export function Badge({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <span className={cx("inline-flex shrink-0 items-center rounded px-2 py-0.5 text-[13px] font-medium", TONES[tone])}>
      {children}
    </span>
  );
}

export function Notice({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <div role="status" className={cx("rounded-md px-3 py-2 text-sm", TONES[tone])}>
      {children}
    </div>
  );
}

export function Card({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-white">
      <header className="flex min-h-11 items-center justify-between gap-3 px-4 pt-3 pb-1">
        <h2 className="font-semibold text-navy">{title}</h2>
        {aside}
      </header>
      <div className="px-4 pb-4">{children}</div>
    </section>
  );
}

const VARIANTS = {
  primary: "bg-navy text-white hover:bg-navy-hover",
  secondary: "border border-line bg-white text-navy hover:bg-tint",
  ghost: "text-muted hover:bg-tint hover:text-navy",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof VARIANTS;
}

export function Button({ variant = "secondary", className, type = "button", ...props }: ButtonProps) {
  return (
    <button
      type={type}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
        "disabled:pointer-events-none disabled:opacity-45",
        VARIANTS[variant],
        className,
      )}
      {...props}
    />
  );
}
