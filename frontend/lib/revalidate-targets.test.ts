import { describe, expect, test, vi } from "vitest";
import { collectTargets, isPaths } from "lib/revalidate-targets";

vi.mock("lib/client", () => ({
  client: {
    posts: {
      list: {
        $get: vi.fn(
          async ({ query }: { query?: { issuer_id?: number } } = {}) =>
            query?.issuer_id ? [{ slug: "univ-post" }] : [{ slug: "all-post" }],
        ),
      },
    },
    pages: { list: { $get: vi.fn(async () => [{ slug: "about" }]) } },
    issuer: { list: { $get: vi.fn(async () => [{ issuer_id: 1 }]) } },
  },
}));

describe("collectTargets", () => {
  test("機関とページの指定", async () => {
    expect(
      await collectTargets({
        issuerIds: [1, 1],
        paths: ["/posts"],
        all: false,
      }),
    ).toEqual(["/posts", "/issuers/1", "/issuers/1/posts/univ-post"]);
  });

  test("すべてのときも、指定された URL（消した固定ページの前の URL など）を足す", async () => {
    expect(
      await collectTargets({ issuerIds: [], paths: ["/old-page"], all: true }),
    ).toEqual([
      "/old-page",
      "/",
      "/posts",
      "/posts/all-post",
      "/about",
      "/issuers/1",
      "/issuers/1/posts/univ-post",
    ]);
  });
});

describe("isPaths", () => {
  test("ポータルの中のパスだけを受け付ける", () => {
    expect(isPaths(["/", "/posts/a-1", "/issuers/1/posts/x_y"])).toBe(true);
    expect(isPaths(["//evil"])).toBe(false);
    expect(isPaths(["/a/../b"])).toBe(false);
    expect(isPaths(["https://example.org/"])).toBe(false);
  });
});
