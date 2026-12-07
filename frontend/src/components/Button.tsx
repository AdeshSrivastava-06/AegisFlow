import React from "react";

type ButtonVariant = "primary" | "secondary" | "danger";
type ButtonSize = "sm" | "md" | "nav" | "hero";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

export function Button({
  variant = "secondary",
  size = "md",
  className = "",
  style,
  children,
  ...rest
}: ButtonProps) {
  const variantClass: Record<ButtonVariant, string> = {
    primary: "btn-aegis-primary",
    secondary: "btn-aegis-secondary",
    danger: "btn-aegis-danger",
  };

  const sizeClass: Record<ButtonSize, string> = {
    sm: "min-h-[40px] md:min-h-[32px] px-3 py-1.5 text-[13px]",
    md: "min-h-[40px] px-3.5 py-2 text-[13px]",
    nav: "h-[40px] px-4 text-[13px]",
    hero: "h-[48px] px-5 text-[14px]",
  };

  const radius = size === "nav" || size === "hero" ? "8px" : "var(--radius-control)";

  return (
    <button
      {...rest}
      className={`group focus-ring inline-flex items-center justify-center gap-2 font-medium transition-all duration-150 disabled:opacity-50 disabled:cursor-not-allowed ${variantClass[variant]} ${sizeClass[size]} ${className}`}
      style={{
        borderRadius: radius,
        ...style,
      }}
    >
      {children}
    </button>
  );
}
