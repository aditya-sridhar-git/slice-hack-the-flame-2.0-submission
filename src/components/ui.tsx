import {
  createContext, useCallback, useContext, useEffect, useId, useRef, useState,
  type ComponentProps, type ReactNode,
} from "react";
import { STATUS_LABEL, type Status } from "../lib/types";

export type Color = "yellow" | "red" | "blue" | "green" | "orange" | "white";

type ButtonProps = ComponentProps<"button"> & {
  variant?: "black" | "yellow" | "red" | "white";
  busy?: boolean;
};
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

export function Card({ color = "white", className = "", ...rest }: ComponentProps<"div"> & { color?: Color }) {
  return <div {...rest} className={`card fill-${color} ${className}`} />;
}

const STATUS_COLOR: Record<Status, Color> = { ready: "blue", active: "orange", done: "green" };
export function StatusTag({ status }: { status: Status }) {
  return <span className={`tag tag-status fill-${STATUS_COLOR[status]}`}>{STATUS_LABEL[status]}</span>;
}

type FieldProps = {
  label: string;
  hint?: string;
  error?: string;
  children: (props: { id: string; className: string; "aria-describedby"?: string; "aria-invalid"?: true }) => ReactNode;
};
/** Label, hint and error around any control. Spread the given props onto the control. */
export function Field({ label, hint, error, children }: FieldProps) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children({
        id,
        className: "input",
        "aria-describedby": note ? `${id}-note` : undefined,
        "aria-invalid": error ? true : undefined,
      })}
      {note && <p id={`${id}-note`} className={error ? "field-error" : "field-hint"}>{note}</p>}
    </div>
  );
}

export function Notice({ color = "yellow", children }: { color?: Color; children: ReactNode }) {
  return <div role={color === "red" ? "alert" : undefined} className={`notice fill-${color}`}>{children}</div>;
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" className="stack">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" />)}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="card fill-red state">
      <h2>This didn't load</h2>
      <p>{message}</p>
      <Button variant="white" onClick={onRetry}>Try again</Button>
    </div>
  );
}

export function EmptyState({ title, text, children }: { title: string; text: string; children?: ReactNode }) {
  return (
    <div className="empty state">
      <h2>{title}</h2>
      <p>{text}</p>
      {children}
    </div>
  );
}

/** Native dialog: focus trapping, Escape and focus return come from the browser. */
export function Modal({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current!;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.querySelector<HTMLElement>(".input")?.focus();
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      className="modal"
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="modal-body">
        <div className="row spread">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-button" aria-label="Close" onClick={onClose}>
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M2 2l12 12M14 2L2 14" stroke="currentColor" strokeWidth="3" /></svg>
          </button>
        </div>
        {open && children}
      </div>
    </dialog>
  );
}

const ToastContext = createContext<(text: string) => void>(() => {});
export const useToast = () => useContext(ToastContext);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ id: number; text: string } | null>(null);
  const show = useCallback((text: string) => setToast({ id: Date.now(), text }), []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 5000);
    return () => clearTimeout(timer);
  }, [toast]);
  return (
    <ToastContext value={show}>
      {children}
      <div className="toasts" role="status">
        {toast && <div key={toast.id} className="toast fill-green">{toast.text}</div>}
      </div>
    </ToastContext>
  );
}
