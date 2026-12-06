import React from "react";

type ButtonVariant = "primary" | "secondary" | "danger";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md";
}

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  style,
  children,
  ...rest
}: ButtonProps) {
  const variantStyles: Record<ButtonVariant, React.CSSProperties> = {
    primary: {
      backgroundColor: "var(--btn-primary-bg)",
      color: "var(--btn-primary-fg)",
      border: "1px solid var(--btn-primary-bg)",
    },
    secondary: {
      backgroundColor: "var(--bg-surface)",
      color: "var(--text-primary)",
      border: "1px solid var(--border)",
    },
    danger: {
      backgroundColor: "var(--block-bg)",
      color: "var(--block-fg)",
      border: "1px solid var(--block-border)",
    },
  };

  const sizeClass =
    size === "sm"
      ? "min-h-[40px] md:min-h-[32px] px-3 py-1.5 text-[13px]"
      : "min-h-[40px] px-3.5 py-2 text-[13px]";

  return (
    <button
      {...rest}
      className={`focus-ring inline-flex items-center justify-center gap-1.5 font-medium transition-colors duration-150 disabled:opacity-50 disabled:cursor-not-allowed ${sizeClass} ${className}`}
      style={{
        borderRadius: "var(--radius-control)",
        ...variantStyles[variant],
        ...style,
      }}
    >
      {children}
    </button>
  );
}
