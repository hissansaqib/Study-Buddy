export type BrandLogoSize = "xs" | "sm" | "md" | "lg" | "xl";

export const BRAND_LOGO_SIZE_PX: Record<BrandLogoSize, number> = {
  xs: 20,
  sm: 28,
  md: 40,
  lg: 56,
  xl: 72,
};

export function getBrandLogoClasses(opts?: {
  size?: BrandLogoSize;
  animated?: boolean;
  className?: string;
}): string {
  const size = opts?.size ?? "sm";
  const classes = ["brand-logo", `brand-logo--${size}`];
  if (opts?.animated) {
    classes.push("brand-logo--animated");
  }
  if (opts?.className && opts.className.trim()) {
    classes.push(opts.className.trim());
  }
  return classes.join(" ");
}

export function getBrandLogoA11yProps(decorative = true): {
  alt: string;
  "aria-hidden"?: "true";
} {
  if (decorative) {
    return { alt: "", "aria-hidden": "true" };
  }
  return { alt: "Study Buddy logo" };
}
