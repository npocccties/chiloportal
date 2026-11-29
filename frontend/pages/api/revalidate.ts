import { createHash, timingSafeEqual } from "node:crypto";
import type { NextApiRequest, NextApiResponse } from "next";
import { REVALIDATE_SECRET } from "lib/env";
import { collectTargets, isIssuerIds, isPaths } from "lib/revalidate-targets";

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
  const targets = await collectTargets({ issuerIds, paths, all });
  const queue = [...targets];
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
