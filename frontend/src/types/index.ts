export type LocalizedItem = {
  id: string;
  title_en: string;
  title_ar: string;
  body_en?: string;
  body_ar?: string;
  category?: string;
  status?: string;
};

export type MediaFile = {
  id: string;
  url: string;
  category: string;
  caption_en?: string;
  caption_ar?: string;
  alt_en: string;
  alt_ar: string;
  is_hero: boolean;
};
