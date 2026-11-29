import { serialize } from "next-mdx-remote/serialize";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import remarkGfm from "remark-gfm";
import rehypeImageSize from "lib/rehype-image-size";

/**
 * 管理画面で書いた本文（Markdown）を、表示用に変換する関数（要：サーバーサイドでの実行）
 *
 * MDX ではなく Markdown として読むので、HTML や JSX は表示しない（そのまま文字にもならず、取り除かれる）。
 */
export async function renderMarkdown(
  source: string,
): Promise<MDXRemoteSerializeResult> {
  return serialize(source, {
    mdxOptions: {
      format: "md",
      remarkPlugins: [remarkGfm],
      rehypePlugins: [rehypeImageSize],
    },
  });
}
