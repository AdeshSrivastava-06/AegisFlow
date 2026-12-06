import React from "react";

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
}

export function Select({ label, id, className = "", style, children, ...rest }: SelectProps) {
  const selectEl = (
    <select
      id={id}
      {...rest}
      className={`focus-ring w-full min-h-[40px] md:min-h-[34px] px-2.5 py-1.5 text-[13px] transition-colors duration-150 ${className}`}
      style={{
        backgroundColor: "var(--bg-surface)",
        color: "var(--text-primary)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-control)",
        ...style,
      }}
    >
      {children}
    </select>
  );

  if (!label) return selectEl;
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
        {label}
      </span>
      {selectEl}
    </label>
  );
}
