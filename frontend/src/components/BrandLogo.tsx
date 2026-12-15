import logoUrl from "../assets/study-buddy-logo.webp";
import {
  BRAND_LOGO_SIZE_PX,
  getBrandLogoA11yProps,
  getBrandLogoClasses,
  type BrandLogoSize,
} from "../brandLogoHelpers.ts";

interface BrandLogoProps {
  size?: BrandLogoSize;
  animated?: boolean;
  decorative?: boolean;
  className?: string;
}

export function BrandLogo({
  size = "sm",
  animated = false,
  decorative = true,
  className,
}: BrandLogoProps) {
  const px = BRAND_LOGO_SIZE_PX[size];
  const rootClass = getBrandLogoClasses({ size, animated, className });
  const a11yProps = getBrandLogoA11yProps(decorative);

  return (
    <span className={rootClass}>
      {animated && <span className="brand-logo-ring" aria-hidden="true" />}
      <span className="brand-logo-frame">
        <img
          src={logoUrl}
          width={px}
          height={px}
          className="brand-logo-img"
          decoding="async"
          {...a11yProps}
        />
      </span>
    </span>
  );
}
