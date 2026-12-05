import type { NextApiRequest, NextApiResponse } from "next";
import { chilowalletClient, getErrorProps } from "lib/client";
import { JWT_DEBUG_VALUE } from "lib/env";
import { toDashboardLists, type DashboardLists } from "lib/badge-status-list";
import type { BadgeStatusList, ErrorCode } from "pages/dashboard";

export type BadgeStatusResponse = DashboardLists & { errorCode?: ErrorCode };

/**
 * ダッシュボードの「受講中のコース」と「取得したバッジ」
 *
 * ウォレットの応答は Moodle への問い合わせを含むので時間がかかる。ダッシュボードの画面は先に返し、
 * この一覧だけをあとから取る（#63・#17）。ウォレットには、利用者のログインのクッキーを渡す。
 */
export default async function handler(
  req: NextApiRequest,
  res: NextApiResponse<BadgeStatusResponse | string>,
) {
  // 利用者ごとの内容なので、エラーも含めてどの応答もキャッシュさせない
  res.setHeader("Cache-Control", "private, no-store");
  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).send("405 Method Not Allowed");
  }
  const cookie = req.cookies.session_cookie ?? JWT_DEBUG_VALUE;
  if (!cookie) return res.status(401).send("401 Unauthorized");
  let response;
  try {
    response = await chilowalletClient.badge.status.list.$get({
      config: { headers: { Cookie: `session_cookie=${cookie}` } },
    });
  } catch (e) {
    // ウォレットが返したエラーの状態コードを、そのまま画面に伝える（つながらないときは 500）。
    // 本文には内部の情報（接続先など）が入りうるので、画面には返さずログにだけ残す
    const { statusCode, title } = await getErrorProps(e).catch(() => ({
      statusCode: 502,
      title: "Unreadable error response from the wallet",
    }));
    console.error(`badge status list: ${statusCode} ${title}`);
    // エラーとして扱えない状態コード（3xx など）は 502 にそろえる
    const status = statusCode >= 400 ? statusCode : 502;
    return res.status(status).send(`${status} Failed to fetch badge status`);
  }
  const badgeStatusList: BadgeStatusList =
    // @ts-expect-error https://github.com/npocccties/chilowallet/issues/92
    response.user_badgestatuslist.lms_badge_list ?? [];
  // @ts-expect-error https://github.com/npocccties/chilowallet/issues/92
  const errorCode: ErrorCode = response.user_badgestatuslist.error_code;
  return res.status(200).json({
    ...toDashboardLists(badgeStatusList),
    ...(errorCode && { errorCode }),
  });
}
