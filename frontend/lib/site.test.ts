import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, test, vi } from "vitest";
import {
  withLayoutProps,
  withStaticLayoutProps,
  menuHref,
  isExternal,
} from "lib/site";

vi.mock("lib/client", () => ({
  client: {
    site: {
      $get: vi.fn(async () => ({
        menu: [{ title: "お問い合わせ", slug: "contact", url: null }],
        top: { buttons: [], body: "", banners: [] },
        dashboard: [],
      })),
    },
  },
}));

/** pages の下の、ページのファイル（API とアプリ全体の設定を除く） */
function pageFiles(dir = "pages"): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory())
      return name === "api" ? [] : pageFiles(path);
    return /\.tsx?$/.test(name) && !name.startsWith("_") ? [path] : [];
  });
}

describe("withLayoutProps", () => {
  test("props にメニュー・フッターの情報を足す", async () => {
    const getProps = withLayoutProps(async () => ({
      props: { a: 1 },
      revalidate: 10,
    }));
    expect(await getProps()).toEqual({
      props: {
        a: 1,
        layout: {
          menu: [{ title: "お問い合わせ", slug: "contact", url: null }],
        },
      },
      revalidate: 10,
    });
  });

  test("リダイレクトや notFound はそのまま返す", async () => {
    const redirect = { redirect: { destination: "/", permanent: false } };
    expect(await withLayoutProps(async () => redirect)()).toEqual(redirect);
    expect(await withLayoutProps(async () => ({ notFound: true }))()).toEqual({
      notFound: true,
    });
  });

  test("ページのデータを得る関数は、すべてメニュー・フッターの情報を足す関数で包んでいる", () => {
    const files = pageFiles();
    expect(files.length).toBeGreaterThan(0);
    for (const file of files) {
      const source = readFileSync(file, "utf8");
      // 前もって作るページは withStaticLayoutProps、開くたびに作るページは withLayoutProps
      const wrappers = {
        getStaticProps: "withStaticLayoutProps",
        getServerSideProps: "withLayoutProps",
      };
      for (const [name, wrapper] of Object.entries(wrappers)) {
        if (!source.includes(name)) continue;
        expect(source, `${file} の ${name}`).toMatch(
          new RegExp(`export const ${name} = ${wrapper}\\(`),
        );
      }
    }
  });
});

describe("withStaticLayoutProps", () => {
  test("動いているときにメニュー・フッターが得られなければ、例外を投げて前のページを残す", async () => {
    const { client } = await import("lib/client");
    vi.mocked(client.site.$get).mockRejectedValueOnce(new Error("down"));
    const getProps = withStaticLayoutProps(async () => ({ props: { a: 1 } }));
    await expect(getProps()).rejects.toThrow("down");
  });

  test("ビルドのときは、メニュー・フッターを空にして短い間隔で作り直す", async () => {
    const { client } = await import("lib/client");
    vi.mocked(client.site.$get).mockRejectedValueOnce(new Error("down"));
    vi.stubEnv("NEXT_PHASE", "phase-production-build");
    try {
      const getProps = withStaticLayoutProps(async () => ({
        props: { a: 1 },
        revalidate: 600,
      }));
      expect(await getProps()).toEqual({
        props: { a: 1, layout: { menu: [] } },
        revalidate: 10,
      });
    } finally {
      vi.unstubAllEnvs();
    }
  });
});

describe("isExternal", () => {
  test("http(s) の URL はポータルの外、/ から始まるパスはポータルの中", () => {
    expect(
      isExternal({ title: "外", slug: null, url: "https://example.org/" }),
    ).toBe(true);
    expect(isExternal({ title: "中", slug: null, url: "/discover" })).toBe(
      false,
    );
    expect(isExternal({ title: "ページ", slug: "contact", url: null })).toBe(
      false,
    );
  });
});

describe("menuHref", () => {
  test("固定ページはそのページ、外部リンクは URL", () => {
    expect(
      menuHref({ title: "リンク", slug: null, url: "https://example.org/" }),
    ).toBe("https://example.org/");
    expect(
      menuHref({ title: "ページ", slug: "contact", url: null }),
    ).toMatchObject({
      pathname: "/[slug]",
      query: { slug: "contact" },
    });
  });
});
