import { describe, test, expect } from "vitest";
import { splitDiscoverNav } from "./discover-nav";
import { DiscoverLink, PortalCategory } from "api/@types";

const category = (id: number, featured: boolean): PortalCategory => ({
  portal_category_id: id,
  name: `カテゴリ${id}`,
  description: "",
  image_url_path: "",
  badges_count: 1,
  featured,
});

const link = (title: string, position: DiscoverLink["position"]) => ({
  title,
  slug: null,
  url: "https://example.org/",
  position,
});

describe("研修コースを探すのサイドメニューの振り分け", () => {
  test("リンクは先頭と最後に分け、それぞれ API の順（表示順）のまま", () => {
    const { topLinks, bottomLinks } = splitDiscoverNav({
      discoverLinks: [link("a", "top"), link("b", "bottom"), link("c", "top")],
      portalCategories: [],
    });
    expect(topLinks.map((l) => l.title)).toEqual(["a", "c"]);
    expect(bottomLinks.map((l) => l.title)).toEqual(["b"]);
  });
  test("目立たせるカテゴリは「カテゴリ」の一覧から外す", () => {
    const { categories, featuredCategories } = splitDiscoverNav({
      discoverLinks: [],
      portalCategories: [
        category(1, false),
        category(8, true),
        category(2, false),
      ],
    });
    expect(categories.map((c) => c.portal_category_id)).toEqual([1, 2]);
    expect(featuredCategories.map((c) => c.portal_category_id)).toEqual([8]);
  });
});
