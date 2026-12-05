import { describe, test, expect, vi, beforeEach } from "vitest";
import type { NextApiRequest, NextApiResponse } from "next";

import handler from "pages/api/badge-status";

// ウォレットには接続せず、応答を差し替える（vi.mock は import より先に動く）
const { walletGet, getErrorProps } = vi.hoisted(() => ({
  walletGet: vi.fn(),
  getErrorProps: vi.fn(),
}));
vi.mock("lib/client", () => ({
  chilowalletClient: { badge: { status: { list: { $get: walletGet } } } },
  getErrorProps,
}));

function call(
  options: { method?: string; cookies?: Record<string, string> } = {},
) {
  const req = {
    method: options.method ?? "GET",
    cookies: options.cookies ?? { session_cookie: "jwt" },
  } as unknown as NextApiRequest;
  const res = {
    statusCode: 200,
    headers: {} as Record<string, string>,
    body: undefined as unknown,
    status(code: number) {
      this.statusCode = code;
      return this;
    },
    setHeader(name: string, value: string) {
      this.headers[name] = value;
      return this;
    },
    send(body: unknown) {
      this.body = body;
      return this;
    },
    json(body: unknown) {
      this.body = body;
      return this;
    },
  };
  return handler(req, res as unknown as NextApiResponse).then(() => res);
}

describe("ダッシュボードの一覧の API", () => {
  beforeEach(() => {
    walletGet.mockReset();
    getErrorProps.mockReset();
  });

  test("GET 以外は 405 で、ウォレットに問い合わせない", async () => {
    const res = await call({ method: "POST" });
    expect(res.statusCode).toBe(405);
    expect(res.headers["Cache-Control"]).toBe("private, no-store");
    expect(walletGet).not.toHaveBeenCalled();
  });

  test("ログインのクッキーがなければ 401 で、ウォレットに問い合わせない", async () => {
    const res = await call({ cookies: {} });
    expect(res.statusCode).toBe(401);
    expect(walletGet).not.toHaveBeenCalled();
  });

  test("クッキーをウォレットに渡し、2つの一覧とエラーコードを返す。キャッシュさせない", async () => {
    walletGet.mockResolvedValue({
      user_badgestatuslist: {
        lms_badge_list: [
          { enrolled: true, imported: false, issued: false, submitted: false },
          { enrolled: false, imported: true, issued: true, submitted: false },
        ],
        error_code: "E10004",
      },
    });
    const res = await call();
    expect(walletGet.mock.calls[0]?.[0]).toEqual({
      config: { headers: { Cookie: "session_cookie=jwt" } },
    });
    expect(res.statusCode).toBe(200);
    expect(res.headers["Cache-Control"]).toBe("private, no-store");
    const body = res.body as {
      currentCourses: unknown[];
      earnedBadges: unknown[];
      errorCode?: string;
    };
    expect(body.currentCourses).toHaveLength(1);
    expect(body.earnedBadges).toHaveLength(1);
    expect(body.errorCode).toBe("E10004");
  });

  test("一覧が null なら、どちらも空でエラーコードは付けない", async () => {
    walletGet.mockResolvedValue({
      user_badgestatuslist: { lms_badge_list: null },
    });
    const res = await call();
    expect(res.body).toEqual({ currentCourses: [], earnedBadges: [] });
  });

  test("ウォレットの 401 はそのまま伝え、本文には中身を出さない", async () => {
    walletGet.mockRejectedValue(new Error("wallet"));
    getErrorProps.mockResolvedValue({
      statusCode: 401,
      title: "internal detail",
    });
    const res = await call();
    expect(res.statusCode).toBe(401);
    expect(res.body).not.toContain("internal detail");
    expect(res.headers["Cache-Control"]).toBe("private, no-store");
  });

  test("ウォレットのエラーの本文が読めなくても 502 で返す", async () => {
    walletGet.mockRejectedValue(new Error("wallet"));
    getErrorProps.mockRejectedValue(new SyntaxError("broken json"));
    const res = await call();
    expect(res.statusCode).toBe(502);
  });

  test("エラーとして扱えない状態コードは 502 にそろえる", async () => {
    walletGet.mockRejectedValue(new Error("wallet"));
    getErrorProps.mockResolvedValue({ statusCode: 302, title: "redirect" });
    const res = await call();
    expect(res.statusCode).toBe(502);
  });
});
