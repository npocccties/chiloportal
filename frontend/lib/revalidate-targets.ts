import { client } from "lib/client";

/** 作り直しの指示の機関（正の整数の配列）か否か */
export const isIssuerIds = (value: unknown): value is number[] =>
  Array.isArray(value) &&
  value.every((id) => Number.isSafeInteger(id) && id > 0);

/** ポータルの中のパスか否か（/ から始まり、// や .. を含まない） */
export const isPaths = (value: unknown): value is string[] =>
  Array.isArray(value) &&
  value.every(
    (path) =>
      typeof path === "string" &&
      path.length <= 512 &&
      /^\/[\w\-/]*$/.test(path) &&
      !path.includes("//"),
  );

export async function pathsOfIssuer(issuerId: number): Promise<string[]> {
  const paths = [`/issuers/${issuerId}`];
  const posts = await client.posts.list
    .$get({ query: { issuer_id: issuerId } })
    .catch(() => []);
  for (const post of posts) {
    paths.push(`/issuers/${issuerId}/posts/${post.slug}`);
  }
  return paths;
}

/** 前もって作るすべてのページ */
export async function allPaths(): Promise<string[]> {
  const [posts, pages, issuers] = await Promise.all([
    client.posts.list.$get().catch(() => []),
    client.pages.list.$get().catch(() => []),
    client.issuer.list.$get().catch(() => []),
  ]);
  const issuerPaths = await Promise.all(
    issuers.map((issuer) => pathsOfIssuer(issuer.issuer_id)),
  );
  return [
    "/",
    "/posts",
    ...posts.map((post) => `/posts/${post.slug}`),
    ...pages.map((page) => `/${page.slug}`),
    ...issuerPaths.flat(),
  ];
}

/**
 * 作り直すページの URL を決める関数
 *
 * すべて（all）のときも、指定された URL（paths）は足す。すべてのページは今ある固定ページ・お知らせから数えるので、
 * URL を変えた・消したものの前の URL は、paths で受け取らないと作り直せない。
 */
export async function collectTargets({
  issuerIds,
  paths,
  all,
}: {
  issuerIds: number[];
  paths: string[];
  all: boolean;
}): Promise<string[]> {
  const issuerPaths = all
    ? await allPaths()
    : (
        await Promise.all(
          [...new Set(issuerIds)].map((id) => pathsOfIssuer(id)),
        )
      ).flat();
  return [...new Set([...paths, ...issuerPaths])];
}
