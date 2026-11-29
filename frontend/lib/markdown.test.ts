import { describe, expect, test } from "vitest";
import { renderMarkdown } from "lib/markdown";

describe("renderMarkdown", () => {
  test("Markdown を変換する", async () => {
    const { compiledSource } = await renderMarkdown(
      "## 見出し\n\n[リンク](https://example.org/)",
    );
    expect(compiledSource).toContain("見出し");
    expect(compiledSource).toContain("https://example.org/");
  });

  test("HTML は取り除き、{ } は式ではなく文字として出す", async () => {
    const { compiledSource } = await renderMarkdown(
      [
        '<script>alert("x")</script>',
        '<div className="a" onClick={() => alert(1)}>本文</div>',
        '<img src="x" onerror="alert(3)">',
        "{alert(2)}",
      ].join("\n\n"),
    );
    expect(compiledSource).not.toContain('alert("x")');
    expect(compiledSource).not.toContain("onClick");
    expect(compiledSource).not.toContain("onerror");
    expect(compiledSource).not.toMatch(/_components\.(script|div|img)\b/);
    // 波かっこは JavaScript として動かず、段落の文字になる
    expect(compiledSource).toContain('children: "{alert(2)}"');
  });
});
