import { imageSizeFromFile } from "image-size/fromFile";
import { visit } from "unist-util-visit";
import { Pluggable } from "unified";

/**
 * マークダウン内のイメージ要素の縦横サイズを取得し属性に渡す Rehype プラグイン
 * https://zenn.dev/elpnt/articles/c17727e9d254ef00ea60#%E5%AE%9F%E8%A3%85
 */
const rehypeImageSize: Pluggable = () => {
  return (tree) => {
    visit(tree, "element", (node) => {
      const src = node.properties.src;
      // public の画像だけ（管理画面でアップロードした /media/ の画像と、外部の画像は除く）
      if (
        node.tagName === "img" &&
        typeof src === "string" &&
        src.startsWith("/") &&
        !src.startsWith("//") &&
        !src.startsWith("/media/") &&
        !src.split("/").includes("..")
      ) {
        imageSizeFromFile("public" + src)
          .then(({ width, height }) => {
            node.properties.width = width;
            node.properties.height = height;
          })
          .catch(() => {});
      }
    });
  };
};

export default rehypeImageSize;
