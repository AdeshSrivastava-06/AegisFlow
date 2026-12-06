import React from "react";

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
}

export function Input({ label, id, className = "", style, ...rest }: InputProps) {
  const inputEl = (
    <input
      id={id}
      {...rest}
      className={`focus-ring w-full min-h-[40px] md:min-h-[34px] px-3 py-1.5 text-[13px] transition-colors duration-150 ${className}`}
      style={{
        backgroundColor: "var(--bg-surface)",
        color: "var(--text-primary)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-control)",
        ...style,
      }}
    />
  );

  if (!label) return inputEl;
  return (
    <label className="flex flex-col gap-1">
      <span className="text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
        {label}
      </span>
      {inputEl}
    </label>
  );
}
