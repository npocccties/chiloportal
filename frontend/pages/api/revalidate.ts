import { createHash, timingSafeEqual } from "node:crypto";
import type { NextApiRequest, NextApiResponse } from "next";
import { client } from "lib/client";
import { REVALIDATE_SECRET } from "lib/env";

/**
 * 管理画面で保存したときに、バックエンドから呼ばれてページを作り直す（オンデマンド再生成）。
 *
 * POST /api/revalidate
 * Authorization: Bearer <REVALIDATE_SECRET>
 * { "issuer_ids": [1, 2], "paths": ["/posts/20260401-01"], "all": true }
 *
 * - issuer_ids：機関のページ（/issuers/番号）と、その機関のお知らせのページ
 * - paths：指定した URL のページ
 * - all：前もって作るすべてのページ（メニュー・フッターを変えたとき）
 */
type Body = { issuer_ids?: unknown; paths?: unknown; all?: unknown };

type Result = { revalidated: string[]; failed: string[] };

// 長さの違いも漏らさないよう、ハッシュにしてから比べる
const digest = (value: string): Buffer =>
  createHash("sha256").update(value).digest();

function authorized(req: NextApiRequest): boolean {
  if (!REVALIDATE_SECRET) return false;
  return timingSafeEqual(
    digest(req.headers.authorization ?? ""),
    digest(`Bearer ${REVALIDATE_SECRET}`),
  );
}

/** 同時に作り直すページの数（すべてのページを作り直すときに、並べて速くする） */
const CONCURRENCY = 4;

const isIssuerIds = (value: unknown): value is number[] =>
  Array.isArray(value) &&
  value.every((id) => Number.isSafeInteger(id) && id > 0);

/** ポータルの中のパスか否か（/ から始まり、// や .. を含まない） */
const isPaths = (value: unknown): value is string[] =>
  Array.isArray(value) &&
  value.every(
    (path) =>
      typeof path === "string" &&
      path.length <= 512 &&
      /^\/[\w\-/]*$/.test(path) &&
      !path.includes("//"),
  );

async function pathsOfIssuer(issuerId: number): Promise<string[]> {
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
async function allPaths(): Promise<string[]> {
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

export default async function handler(
  req: NextApiRequest,
  res: NextApiResponse<Result | string>,
) {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return res.status(405).send("405 Method Not Allowed");
  }
  if (!authorized(req)) return res.status(401).send("401 Unauthorized");
  const {
    issuer_ids: issuerIds = [],
    paths = [],
    all = false,
  } = (req.body ?? {}) as Body;
  if (!isIssuerIds(issuerIds) || !isPaths(paths) || typeof all !== "boolean") {
    return res.status(400).send("400 Bad Request");
  }
  const result: Result = { revalidated: [], failed: [] };
  const targets = all
    ? await allPaths()
    : [
        ...paths,
        ...(
          await Promise.all(
            [...new Set(issuerIds)].map((id) => pathsOfIssuer(id)),
          )
        ).flat(),
      ];
  const queue = [...new Set(targets)];
  const worker = async () => {
    for (let path = queue.shift(); path; path = queue.shift()) {
      try {
        await res.revalidate(path);
        result.revalidated.push(path);
      } catch {
        result.failed.push(path);
      }
    }
  };
  await Promise.all(Array.from({ length: CONCURRENCY }, worker));
  return res.status(200).json(result);
}
