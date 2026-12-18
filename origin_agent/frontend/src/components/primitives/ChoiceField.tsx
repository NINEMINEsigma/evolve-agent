import { useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from "react";

export interface ChoiceOption {
  value: string;
  label: string;
  group?: string;
  disabled?: boolean;
}

interface ChoiceFieldProps {
  id: string;
  labelId: string;
  value: string;
  options: readonly ChoiceOption[];
  disabled?: boolean;
  invalid?: boolean;
  describedBy?: string;
  onChange(value: string): void;
}

export default function ChoiceField({ id, labelId, value, options, disabled, invalid, describedBy, onChange }: ChoiceFieldProps) {
  const listId = useId();
  const valueId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const initialDirection = useRef<"forward" | "backward" | "selected">("selected");
  const [expanded, setExpanded] = useState(false);
  const unavailable = disabled || !options.some((option) => !option.disabled);
  const open = expanded && !unavailable;
  const selected = options.find((option) => option.value === value);
  const buttons = () => Array.from(list.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);

  useEffect(() => { if (unavailable) setExpanded(false); }, [unavailable]);
  useLayoutEffect(() => {
    if (!open) return;
    const items = buttons();
    const next = initialDirection.current === "backward" ? items[items.length - 1]
      : initialDirection.current === "forward" ? items[0]
      : items.find((item) => item.getAttribute("aria-pressed") === "true") ?? items[0];
    next?.focus();
  }, [open]);

  const dismiss = () => { trigger.current?.focus({ preventScroll: true }); setExpanded(false); };
  const handleKeys = (event: KeyboardEvent<HTMLDivElement>) => {
    if (unavailable) return;
    if (open && event.key === "Escape") {
      event.preventDefault(); event.stopPropagation(); dismiss();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp" || (open && (event.key === "Home" || event.key === "End"))) {
      event.preventDefault(); event.stopPropagation();
      if (!open) {
        initialDirection.current = event.key === "ArrowUp" ? "backward" : "forward";
        setExpanded(true);
        return;
      }
      const items = buttons();
      const current = items.indexOf(event.target as HTMLButtonElement);
      const last = items.length - 1;
      const next = event.key === "Home" ? 0 : event.key === "End" ? last
        : event.key === "ArrowDown" ? (current === last ? 0 : current + 1) : (current <= 0 ? last : current - 1);
      items[next]?.focus();
    }
  };

  return <div className="ui-choice" data-choice-open={open || undefined} onKeyDown={handleKeys}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setExpanded(false); }}>
    <button ref={trigger} id={id} type="button" className="ui-choice-trigger" aria-expanded={open}
      aria-controls={listId} aria-labelledby={`${labelId} ${valueId}`} aria-describedby={describedBy}
      aria-invalid={invalid || undefined} disabled={unavailable} onClick={() => {
        initialDirection.current = "selected";
        setExpanded(!open);
      }}>
      <span id={valueId}>{selected?.label ?? (value || "—")}</span>
    </button>
    <div ref={list} id={listId} className="ui-choice-options" role="group" aria-labelledby={labelId} hidden={!open}>
      {options.map((option, index) => <div key={option.value} className="ui-choice-row">
        {option.group && option.group !== options[index - 1]?.group && <span className="ui-choice-group">{option.group}</span>}
        <button type="button" className="ui-choice-option" aria-pressed={option.value === value}
          disabled={option.disabled} tabIndex={-1} onClick={() => {
            dismiss();
            if (option.value !== value) onChange(option.value);
          }}>{option.label}</button>
      </div>)}
    </div>
  </div>;
}
