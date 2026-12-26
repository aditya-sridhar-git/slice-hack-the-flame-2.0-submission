import type { ComponentProps, ReactNode } from "react";

type ButtonProps = ComponentProps<"button"> & { variant?: "black" | "white"; busy?: boolean };
export function Button({ variant = "black", busy, className = "", children, onClick, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      className={`button button-${variant} ${className}`}
      aria-disabled={busy || undefined}
      // aria-disabled keeps keyboard focus on the button while it works.
      onClick={busy ? (e) => e.preventDefault() : onClick}
    >
      {children}
    </button>
  );
}

export function Notice({ color = "orange", children }: { color?: "orange" | "red"; children: ReactNode }) {
  return <div role={color === "red" ? "alert" : undefined} className={`notice fill-${color}`}>{children}</div>;
}

export function Loading({ text, rows = 3 }: { text: string; rows?: number }) {
  return (
    <div role="status" className="stack">
      <p>{text}</p>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" />)}
    </div>
  );
}
