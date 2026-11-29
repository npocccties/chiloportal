import Image from "next/image";
import { MDXRemote } from "next-mdx-remote";
import { MDXRemoteSerializeResult } from "next-mdx-remote";

type Props = MDXRemoteSerializeResult & {
  /** リンクを開く先（ダッシュボードの案内は新しいタブで開く） */
  linkTarget?: "_blank";
};

const components = {
  img: (
    props: Pick<
      React.ImgHTMLAttributes<HTMLImageElement>,
      "src" | "width" | "height" | "alt"
    >,
  ) => {
    /* eslint-disable @next/next/no-img-element */
    // Markdown の画像の src は常に文字列（React 19 の型では Blob も許されるため除外する）
    if (typeof props.src !== "string" || !props.src)
      return <img alt="" src="" />;
    try {
      new URL(props.src);
      /*
        NOTE: 事前に許可したホスト以外画像最適化の対象にできない
        See Also: https://nextjs.org/docs/messages/next-image-unconfigured-host
      */
      return <img alt="" {...props} />;
    } catch {
      // 画像最適化（next/image）は、public の画像で縦横のサイズが分かるものだけに使う（lib/rehype-image-size.ts）。
      // 管理画面でアップロードした画像（/media/）や、書き方の誤った src（例：foo.png）は、そのまま img で出す
      // （next/image にサイズのない画像を渡すと、ページの表示が失敗するため）
      const { width, height } = props;
      if (
        props.src.startsWith("/") &&
        !props.src.startsWith("/media/") &&
        width &&
        height
      )
        return (
          <Image
            alt=""
            {...props}
            src={props.src}
            width={Number(width)}
            height={Number(height)}
          />
        );
      return <img alt="" {...props} />;
    }
  },
};

export default function Markdown({ linkTarget, ...props }: Props) {
  return (
    <MDXRemote
      {...props}
      components={
        linkTarget
          ? {
              ...components,
              a: (anchor: React.AnchorHTMLAttributes<HTMLAnchorElement>) => (
                <a {...anchor} target={linkTarget} rel="noopener noreferrer" />
              ),
            }
          : components
      }
    />
  );
}
