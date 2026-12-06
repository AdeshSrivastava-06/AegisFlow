export interface TabOption<T extends string> {
  id: T;
  label: string;
}

interface TabsProps<T extends string> {
  options: TabOption<T>[];
  value: T;
  onChange: (value: T) => void;
}

export function Tabs<T extends string>({ options, value, onChange }: TabsProps<T>) {
  return (
    <div
      className="flex items-center gap-1 overflow-x-auto border-b"
      style={{ borderColor: "var(--border)" }}
      role="tablist"
    >
      {options.map((opt) => {
        const active = opt.id === value;
        return (
          <button
            key={opt.id}
            role="tab"
            aria-selected={active}
            type="button"
            onClick={() => onChange(opt.id)}
            className="focus-ring min-h-[40px] px-3 py-2 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 border-b-2 -mb-px"
            style={{
              color: active ? "var(--accent)" : "var(--text-secondary)",
              borderBottomColor: active ? "var(--accent)" : "transparent",
            }}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
