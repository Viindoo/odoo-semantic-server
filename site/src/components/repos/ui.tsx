// SPDX-License-Identifier: AGPL-3.0-or-later
// Building blocks of the Profiles & Repositories page: styles, badge, time,
// modal dialog, action menu.
import {
  Fragment, useEffect, useId, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode,
} from 'react';
import { formatTimestamp } from '../../lib/jobs';

const FOCUS = 'focus:outline-none focus-visible:ring-2 focus-visible:ring-viindoo-primary-deep';
const DISABLED = 'disabled:opacity-50 disabled:cursor-not-allowed';

export const BTN = `inline-flex items-center justify-center gap-1.5 rounded-lg text-sm font-medium px-3 py-1.5 transition-colors whitespace-nowrap border border-gray-300 bg-white text-gray-700 hover:bg-gray-50 ${FOCUS} ${DISABLED}`;
export const BTN_PRIMARY = `inline-flex items-center justify-center gap-1.5 rounded-lg text-sm font-medium px-3 py-1.5 transition-colors whitespace-nowrap border border-transparent bg-viindoo-primary text-viindoo-bg-0 hover:bg-viindoo-primary-bright ${FOCUS} ${DISABLED}`;
export const BTN_DANGER = `inline-flex items-center justify-center gap-1.5 rounded-lg text-sm font-medium px-3 py-1.5 transition-colors whitespace-nowrap border border-transparent bg-viindoo-danger text-white hover:bg-viindoo-danger-deep ${FOCUS} ${DISABLED}`;
export const INPUT = 'w-full border border-gray-300 rounded-lg px-3 py-2 text-sm text-gray-900 bg-white focus:outline-none focus:ring-2 focus:ring-viindoo-primary-deep disabled:bg-gray-100 disabled:text-gray-500';
export const LINK = `text-viindoo-primary-text underline rounded ${FOCUS}`;

export type Tone = 'ok' | 'warn' | 'error' | 'info' | 'mute';

const TONE: Record<Tone, string> = {
  ok: 'bg-green-100 text-green-700',
  warn: 'bg-amber-100 text-amber-800',
  error: 'bg-red-100 text-red-700',
  info: 'bg-viindoo-info/10 text-viindoo-info-deep',
  mute: 'bg-gray-100 text-gray-600',
};

export function Badge({ tone, title, testid, children }: {
  tone: Tone; title?: string; testid?: string; children: ReactNode;
}) {
  return (
    <span
      title={title}
      data-testid={testid}
      className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${TONE[tone]}`}
    >{children}</span>
  );
}

/**
 * A timestamp in the viewer's time zone. The server does not know that zone,
 * so the text appears once the page runs in the browser.
 */
export function Time({ iso, short = false }: { iso: string | null | undefined; short?: boolean }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const text = mounted ? formatTimestamp(iso) : '';
  const thisYear = short && text.startsWith(`${new Date().getFullYear()}-`);
  return <span className="whitespace-nowrap" title={text}>{thisYear ? text.slice(5) : text}</span>;
}

/** A URL, a path or a text holding one: wraps after "/" and ":", never inside a name. */
export function Wrapping({ text }: { text: string }) {
  return <>{text.split(/(?<=[/:])(?![/:])/).map((part, i) => <Fragment key={i}>{i > 0 && <wbr />}{part}</Fragment>)}</>;
}

export function Field({ label, hint, children }: {
  label: string; hint?: ReactNode; children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-xs font-medium text-gray-600 mb-1">{label}</label>
      {children(id)}
      {hint && <p className="text-xs text-gray-500 mt-1">{hint}</p>}
    </div>
  );
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary';

interface DialogProps {
  title: string;
  testid: string;
  /** Also called on Escape. */
  onClose: () => void;
  /** A request is in flight: the dialog stays open until it answers. */
  busy?: boolean;
  wide?: boolean;
  error?: string | null;
  children: ReactNode;
  footer: ReactNode;
  /** Makes the dialog a form: Enter submits it. */
  onSubmit?: () => void;
}

/** Modal dialog: Escape closes it, Tab stays inside, focus returns to the opener. */
export function Dialog({
  title, testid, onClose, busy = false, wide = false, error = null, children, footer, onSubmit,
}: DialogProps) {
  const titleId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = () => { if (!busy) onClose(); };

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const first = panel.current?.querySelector<HTMLElement>('[data-autofocus]')
      ?? panel.current?.querySelector<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea');
    (first ?? panel.current)?.focus();

    function onKeyDown(e: KeyboardEvent) {
      // The MFA prompt opens above this dialog and handles its own keys.
      if (document.querySelector('[data-testid="step-up-modal"]')) return;
      if (e.key === 'Escape') {
        close.current();
        return;
      }
      if (e.key !== 'Tab' || !panel.current) return;
      const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
      if (items.length === 0) return;
      const current = document.activeElement;
      const inside = panel.current.contains(current) && current !== panel.current;
      const edge = e.shiftKey ? items[0] : items[items.length - 1];
      if (!inside || current === edge) {
        e.preventDefault();
        (e.shiftKey ? items[items.length - 1] : items[0]).focus();
      }
    }
    // Capture: runs before the MFA prompt's own Escape handler closes it.
    window.addEventListener('keydown', onKeyDown, true);
    return () => {
      window.removeEventListener('keydown', onKeyDown, true);
      if (opener?.isConnected) opener.focus();
    };
  }, []);

  const body = (
    <>
      <div className="flex items-start justify-between gap-4 px-6 pt-5 pb-3">
        <h2 id={titleId} className="text-lg font-bold text-gray-900 break-words min-w-0">{title}</h2>
        <button
          type="button"
          onClick={() => close.current()}
          disabled={busy}
          aria-label="Close"
          className={`text-gray-500 hover:text-gray-700 text-xl leading-none px-1 rounded ${FOCUS} ${DISABLED}`}
        >&times;</button>
      </div>
      <div className="px-6 pb-4 overflow-y-auto min-h-0 space-y-4">
        {children}
        {error && (
          <p role="alert" data-testid={`${testid}-error`} className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2 break-words">
            {error}
          </p>
        )}
      </div>
      <div className="flex flex-wrap justify-end gap-2 px-6 py-4 border-t border-gray-100">{footer}</div>
    </>
  );
  const shape = 'flex flex-col min-h-0 max-h-[88vh]';

  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center bg-black/40 px-4 pt-[6vh]">
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        data-testid={testid}
        tabIndex={-1}
        className={`bg-white rounded-2xl shadow-2xl w-full focus:outline-none ${wide ? 'max-w-3xl' : 'max-w-lg'}`}
      >
        {onSubmit ? (
          <form className={shape} onSubmit={(e: FormEvent) => { e.preventDefault(); if (!busy) onSubmit(); }}>
            {body}
          </form>
        ) : <div className={shape}>{body}</div>}
      </div>
    </div>
  );
}

export interface MenuItem {
  label: string;
  testid: string;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  title?: string;
}

/** A "..." button that opens a list of actions. */
export function ActionMenu({ label, testid, items }: {
  label: string; testid: string; items: MenuItem[];
}) {
  const [place, setPlace] = useState<{ top: number; right: number } | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const open = place !== null;

  function toggle() {
    if (open || !trigger.current) {
      setPlace(null);
      return;
    }
    const box = trigger.current.getBoundingClientRect();
    // Fixed to the viewport, so a scrolling table does not clip the list.
    setPlace({ top: box.bottom + 4, right: document.documentElement.clientWidth - box.right });
  }

  useLayoutEffect(() => {
    if (!place || !panel.current || !trigger.current) return;
    const height = panel.current.offsetHeight;
    if (place.top + height > window.innerHeight) {
      const above = trigger.current.getBoundingClientRect().top - height - 4;
      if (above > 0 && above !== place.top) setPlace({ ...place, top: above });
    }
    if (!panel.current.contains(document.activeElement)) {
      panel.current.querySelector<HTMLElement>('button:not([disabled])')?.focus();
    }
  }, [place]);

  useEffect(() => {
    if (!open) return;
    const close = () => setPlace(null);
    function onPointerDown(e: MouseEvent) {
      const target = e.target as Node;
      if (!panel.current?.contains(target) && !trigger.current?.contains(target)) close();
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Tab' || e.key === 'Escape') {
        close();
        trigger.current?.focus();
      }
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      e.preventDefault();
      const buttons = [...(panel.current?.querySelectorAll<HTMLElement>('button:not([disabled])') ?? [])];
      const at = buttons.indexOf(document.activeElement as HTMLElement);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      buttons[(at + step + buttons.length) % buttons.length]?.focus();
    }
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    window.addEventListener('resize', close);
    document.addEventListener('scroll', close, true);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('resize', close);
      document.removeEventListener('scroll', close, true);
    };
  }, [open]);

  return (
    <>
      <button
        ref={trigger}
        type="button"
        onClick={toggle}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={label}
        title={label}
        data-testid={testid}
        className={`${BTN} px-2 py-1 leading-none`}
      >
        <span aria-hidden="true">&#8943;</span>
      </button>
      {place && (
        <div
          ref={panel}
          role="menu"
          aria-label={label}
          style={{ top: place.top, right: place.right }}
          className="fixed z-30 w-52 rounded-xl bg-white shadow-lg ring-1 ring-black/10 py-1 text-left"
        >
          {items.map((item) => (
            <button
              key={item.testid}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              title={item.title}
              data-testid={item.testid}
              onClick={() => {
                setPlace(null);
                // A dialog opened by the item returns the focus here.
                trigger.current?.focus();
                item.onSelect();
              }}
              className={`block w-full text-left px-4 py-2 text-sm hover:bg-gray-100 focus:outline-none focus:bg-gray-100 ${DISABLED} ${item.danger ? 'text-viindoo-danger' : 'text-gray-700'}`}
            >{item.label}</button>
          ))}
        </div>
      )}
    </>
  );
}
