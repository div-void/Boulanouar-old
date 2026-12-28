/**
 * Local launch images, converted from the original JPEGs to responsive WebP.
 *
 * Each image ships three widths so phones download the small variant and
 * large screens get the sharp one. The intrinsic dimensions are kept for
 * width/height attributes, which Reserve layout space and prevent CLS.
 */
export interface ResponsiveImage {
  src: string;
  srcSet: string;
  width: number;
  height: number;
}

export const campusGateImage: ResponsiveImage = {
  src: "/images/campus-gate.webp",
  srcSet:
    "/images/campus-gate-960.webp 960w, /images/campus-gate-1280.webp 1280w, /images/campus-gate.webp 1672w",
  width: 1672,
  height: 941
};

export const schoolCourtyardImage: ResponsiveImage = {
  src: "/images/school-courtyard.webp",
  srcSet:
    "/images/school-courtyard-960.webp 960w, /images/school-courtyard-1280.webp 1280w, /images/school-courtyard.webp 1527w",
  width: 1527,
  height: 704
};

/** A browser-sized variant for the decorative auth-panel background. */
export const schoolCourtyardBackground = "/images/school-courtyard-1280.webp";
