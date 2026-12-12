import { DiscoverLink, PortalCategory } from "api/@types";

/** 研修コースを探すのサイドメニューに出すものを、出す場所ごとに分ける */
export function splitDiscoverNav({
  discoverLinks,
  portalCategories,
}: {
  discoverLinks: DiscoverLink[];
  portalCategories: PortalCategory[];
}): {
  /** 先頭（「すべてのコース」の上）に出すリンク */
  topLinks: DiscoverLink[];
  /** 最後（教員育成指標の下）に出すリンク */
  bottomLinks: DiscoverLink[];
  /** 「カテゴリ」の一覧に出すカテゴリ */
  categories: PortalCategory[];
  /** 「カテゴリ」の一覧から外し、単独の項目として出すカテゴリ */
  featuredCategories: PortalCategory[];
} {
  return {
    topLinks: discoverLinks.filter((link) => link.position === "top"),
    bottomLinks: discoverLinks.filter((link) => link.position === "bottom"),
    categories: portalCategories.filter((category) => !category.featured),
    featuredCategories: portalCategories.filter(
      (category) => category.featured,
    ),
  };
}
