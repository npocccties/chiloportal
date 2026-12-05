import { describe, test, expect } from "vitest";
import {
  isCurrentCourse,
  isEarnedBadge,
  isEarnableBadge,
  sortByDescendingAccessDateTime,
  sortByDescendingImportDateTime,
  toDashboardLists,
} from "./badge-status-list";
import { BadgeStatusList, BadgeStatus } from "pages/dashboard";

const base: BadgeStatus = {
  enrolled: false,
  issued: false,
  imported: false,
  submitted: false,
  lms_id: 0,
  lms_name: "LMS",
};

describe("受講中のコースの判定", () => {
  test("受講中かつ未インポートのとき該当", () => {
    const status: BadgeStatus = {
      ...base,
      enrolled: true,
    };
    const result = isCurrentCourse(status);
    expect(result).toEqual(true);
  });
  test("受講中かつインポート済みのとき非該当", () => {
    const status: BadgeStatus = {
      ...base,
      enrolled: true,
      imported: true,
    };
    const result = isCurrentCourse(status);
    expect(result).toEqual(false);
  });
  test("未受講かつ未インポートのとき非該当", () => {
    const status: BadgeStatus = base;
    const result = isCurrentCourse(status);
    expect(result).toEqual(false);
  });
});

describe("取得済みのバッジの判定", () => {
  test("受講中かつ未インポートのとき該当", () => {
    const status: BadgeStatus = {
      ...base,
      imported: true,
    };
    const result = isEarnedBadge(status);
    expect(result).toEqual(true);
  });
  test("未インポートのとき非該当", () => {
    const status: BadgeStatus = base;
    const result = isEarnedBadge(status);
    expect(result).toEqual(false);
  });
});

describe("取得可能なバッジの判定", () => {
  test("発行済みかつ未インポートのとき該当", () => {
    const status: BadgeStatus = {
      ...base,
      issued: true,
    };
    const result = isEarnableBadge(status);
    expect(result).toEqual(true);
  });
  test("発行済みかつインポート済みのとき非該当", () => {
    const status: BadgeStatus = {
      ...base,
      issued: true,
      imported: true,
    };
    const result = isEarnableBadge(status);
    expect(result).toEqual(false);
  });
  test("未発行かつ未インポートのとき非該当", () => {
    const status: BadgeStatus = base;
    const result = isEarnableBadge(status);
    expect(result).toEqual(false);
  });
});

test("最終アクセス日時降順に並べ替え", () => {
  const badgeStatusList: BadgeStatusList = [
    { ...base, accessed_at: "2025-05-01T00:00:01.000Z" },
    { ...base, accessed_at: "2025-05-01T00:00:03.000Z" },
    { ...base, accessed_at: "2025-05-01T00:00:02.000Z" },
  ];
  const result = badgeStatusList.toSorted(sortByDescendingAccessDateTime);
  expect(result).toEqual([
    { ...base, accessed_at: "2025-05-01T00:00:03.000Z" },
    { ...base, accessed_at: "2025-05-01T00:00:02.000Z" },
    { ...base, accessed_at: "2025-05-01T00:00:01.000Z" },
  ]);
});

test("インポート日時降順に並べ替え", () => {
  const badgeStatusList: BadgeStatusList = [
    { ...base, imported_at: "2025-05-01T00:00:01.000Z" },
    { ...base, imported_at: "2025-05-01T00:00:03.000Z" },
    { ...base, imported_at: "2025-05-01T00:00:02.000Z" },
  ];
  const result = badgeStatusList.toSorted(sortByDescendingImportDateTime);
  expect(result).toEqual([
    { ...base, imported_at: "2025-05-01T00:00:03.000Z" },
    { ...base, imported_at: "2025-05-01T00:00:02.000Z" },
    { ...base, imported_at: "2025-05-01T00:00:01.000Z" },
  ]);
});

describe("ダッシュボードの2つの一覧への振り分け", () => {
  test("受講中のコースは取得できるものを先に、それぞれ最終アクセス日時の新しい順", () => {
    const old: BadgeStatus = {
      ...base,
      enrolled: true,
      badge_name: "old",
      accessed_at: "2026-01-01T00:00:00Z",
    };
    const recent: BadgeStatus = {
      ...base,
      enrolled: true,
      badge_name: "recent",
      accessed_at: "2026-03-01T00:00:00Z",
    };
    const earnable: BadgeStatus = {
      ...base,
      enrolled: true,
      issued: true,
      badge_name: "earnable",
      accessed_at: "2025-01-01T00:00:00Z",
    };
    const { currentCourses } = toDashboardLists([old, earnable, recent]);
    expect(currentCourses.map((s) => s.badge_name)).toEqual([
      "earnable",
      "recent",
      "old",
    ]);
  });
  test("取得したバッジはインポート日時の新しい順で、受講中のコースには入らない", () => {
    const first: BadgeStatus = {
      ...base,
      enrolled: true,
      imported: true,
      badge_name: "first",
      imported_at: "2026-01-01T00:00:00Z",
    };
    const second: BadgeStatus = {
      ...base,
      imported: true,
      badge_name: "second",
      imported_at: "2026-02-01T00:00:00Z",
    };
    const { currentCourses, earnedBadges } = toDashboardLists([first, second]);
    expect(currentCourses).toEqual([]);
    expect(earnedBadges.map((s) => s.badge_name)).toEqual(["second", "first"]);
  });
  test("空の一覧では、どちらも空", () => {
    expect(toDashboardLists([])).toEqual({
      currentCourses: [],
      earnedBadges: [],
    });
  });
});
