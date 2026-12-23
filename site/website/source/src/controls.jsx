import { useId, useRef } from 'react';

const paths = {
  layers: <path d="m12 3 9 4.8-9 4.9-9-4.9L12 3Zm9 9.3L12 17l-9-4.7m18 4.6L12 21.7l-9-4.8" />,
  chevron: <path d="m7 10 5 5 5-5" />,
  expand: <path d="M7 17 17 7M7 7h10v10" />,
  play: <path d="M8 5.8v12.4L18.8 12 8 5.8Z" fill="currentColor" />,
  pause: <path d="M9 5.5v13m6-13v13" strokeWidth="2.6" />,
  restart: <path d="M5 9a7.5 7.5 0 1 1-.2 5.6M5 4v5h5" />,
  video: <path d="M3.5 6.5h12v11h-12zm12 4.7 5-3v7.6l-5-3" />,
  timeline: <path d="M3 12h18M6 8v8m6-11v14m6-11v8" />,
  waveform: <path d="M2.5 12H6l2-5 3.5 10 3-12 2.5 7h4.5" />,
  check: <path d="m5.8 12 4.3 4.2 8.1-8.4" />,
  close: <path d="m7 7 10 10M17 7 7 17" />,
  link: <path d="m10 13 4-4m-6.4 6.4-1.2 1.2a3.2 3.2 0 0 1-4.5-4.5l4.3-4.3a3.2 3.2 0 0 1 4.6 0m5.6.6 1.2-1.2a3.2 3.2 0 0 1 4.5 4.5l-4.3 4.3a3.2 3.2 0 0 1-4.6 0" />,
  policy: <path d="M4 12h4l3-5 3 10 2-5h4M4 5h16v14H4z" />,
  alert: <path d="M12 5 3 19h18L12 5Zm0 5v4m0 2.5h.01" />,
  route: <path d="M5 12h6m0 0 5-6h3m-3 12h3m-8-6 5 6m1-14 2 2-2 2m0 8 2 2-2 2" />,
  grip: <path d="M9 4h6v4H9zM5 8h14v5M5 8v5l3 3m11-3-3 3m-6-1h4v5h-4z" />,
};

export function Icon({ name }) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65"
    strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

export function Segmented({ label, value, items, onChange, className = '', controls }) {
  const group = useId();
  const index = items.findIndex(item => item.value === value);
  return <div className={`segment ${className}`} role="radiogroup" aria-label={label}
    style={{ '--segment-index': index }}>
    {items.map(item => <label key={item.value} className={item.value === value ? 'selected' : undefined}>
      <input type="radio" name={group} checked={item.value === value} aria-controls={controls?.[item.value]}
        onChange={() => onChange(item.value)} />
      {item.icon && <Icon name={item.icon} />}
      {item.mark && <i className={`lane-mark ${item.mark}`} aria-hidden="true" />}
      <span>{item.label}</span>
    </label>)}
  </div>;
}

export function Flyout({ label, trigger, children, kind = 'method', align = 'right', className = '' }) {
  const id = useId();
  const popover = useRef(null);
  const invoker = useRef(null);

  function position(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    const width = Math.min(kind === 'case' ? 380 : kind === 'speed' ? 150 : 220, window.innerWidth - 24);
    const origin = align === 'left' ? rect.left : rect.right - width;
    const left = Math.min(Math.max(12, origin), window.innerWidth - width - 12);
    const below = window.innerHeight - rect.bottom;
    const above = rect.top;
    const height = kind === 'case' ? 355 : 168;
    const opensUp = below < height && above > below;
    const node = popover.current;
    node.style.setProperty('--flyout-width', `${width}px`);
    node.style.setProperty('--flyout-left', `${left}px`);
    node.style.setProperty('--flyout-top', opensUp ? 'auto' : `${rect.bottom + 7}px`);
    node.style.setProperty('--flyout-bottom', opensUp ? `${window.innerHeight - rect.top + 7}px` : 'auto');
    node.style.setProperty('--flyout-from', opensUp ? '8px' : '-8px');
    node.style.setProperty('--flyout-height', `${(opensUp ? above : below) - 16}px`);
  }

  function close() {
    popover.current.hidePopover();
    invoker.current.focus();
  }

  return <>
    <button ref={invoker} type="button" className={`btn ${className}`} aria-label={label}
      popoverTarget={id} onClick={position}>{trigger}</button>
    <div className={`flyout flyout-${kind}`} id={id} popover="auto" ref={popover}
      role="group" aria-label={label}>{children(close)}</div>
  </>;
}

export function Option({ current, children, onClick }) {
  return <button type="button" className="flyout-choice" aria-pressed={current} onClick={onClick}>
    {children}{current && <Icon name="check" />}
  </button>;
}
