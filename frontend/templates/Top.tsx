import Link from "next/link";
import Image from "next/image";
import { Props } from "pages";
import { pagesPath } from "lib/$path";
import { Icon } from "@iconify/react";
import Markdown from "components/Markdown";

/** トップページのボタン（「研修コースを探す」と同じ見た目） */
const buttonClassName =
  "jumpu-button bg-[#343d5e] text-white text-base md:text-xl font-bold w-80 md:w-96 py-[1em] rounded-full border-[3px] border-white relative inline-flex items-center justify-center";

/**
 * トップページの文章（Markdown）の書式。背景の上で読めるよう白い文字にし、中央に寄せる。
 * リンクと段落の見た目は、以前のトップの欄（リンクを並べる使い方）と同じにする。
 */
const bodyClassName = [
  "text-sm text-white",
  "[&_a]:underline [&_a]:underline-offset-4 [&_p]:mb-2",
  "[&_h1]:text-2xl [&_h1]:font-bold [&_h1]:mt-6 [&_h1]:mb-3",
  "[&_h2]:text-xl [&_h2]:font-bold [&_h2]:mt-5 [&_h2]:mb-2",
  "[&_h3]:text-base [&_h3]:font-bold [&_h3]:mt-4 [&_h3]:mb-2",
  "[&_h4]:font-bold [&_h5]:font-bold [&_h6]:font-bold",
  "[&_ul]:list-disc [&_ul]:list-inside [&_ul]:mb-2",
  "[&_ol]:list-decimal [&_ol]:list-inside [&_ol]:mb-2",
  "[&_li_ul]:mb-0 [&_li_ol]:mb-0 [&_.contains-task-list]:list-none",
  "[&_blockquote]:inline-block [&_blockquote]:border-l-4 [&_blockquote]:border-white/60 [&_blockquote]:pl-4 [&_blockquote]:mb-2",
  "[&_code]:bg-white/20 [&_code]:rounded-sm [&_code]:px-1",
  "[&_pre]:inline-block [&_pre]:max-w-full [&_pre]:overflow-x-auto [&_pre]:text-left [&_pre]:bg-black/40 [&_pre]:rounded-md [&_pre]:p-4 [&_pre]:mb-2",
  "[&_pre_code]:bg-transparent [&_pre_code]:p-0",
  "[&_table]:mx-auto [&_table]:mb-2 [&_table]:text-left",
  "[&_th]:border [&_th]:border-white/60 [&_th]:px-3 [&_th]:py-1",
  "[&_td]:border [&_td]:border-white/60 [&_td]:px-3 [&_td]:py-1",
  "[&_img]:mx-auto [&_img]:max-w-full [&_img]:h-auto [&_img]:max-h-80 [&_img]:mb-2",
  "[&_hr]:my-4 [&_hr]:border-white/60",
].join(" ");

function ButtonContent({ label }: { label: string }) {
  return (
    <>
      {label}
      <Icon
        icon="fa6-solid:chevron-right"
        className="text-base text-white absolute right-4 top-1/2 -translate-y-1/2"
      />
    </>
  );
}

export default function Top({ buttons, source, banners }: Props) {
  return (
    <article className="container px-6 text-center py-32">
      <style jsx global>
        {`
          body {
            background-image: url("/top-bg.png");
            background-size: cover;
            background-position: center;
          }
        `}
      </style>
      <h1 className="mb-14 md:mb-28 px-6 md:px-0">
        <Image
          className="inline-block w-[510px] md:w-[612px] h-auto"
          src="/logo.svg"
          width={128}
          height={32}
          alt="OZONE-EDU"
        />
      </h1>
      <p className="text-xl md:text-5xl tracking-tight text-white font-bold mb-10">
        自ら学びつづけるすべての人々へ
      </p>
      <Link
        href={pagesPath.discover.$url({ query: {} })}
        className={`${buttonClassName} mb-6`}
      >
        <ButtonContent label="研修コースを探す" />
      </Link>
      {buttons.length > 0 && (
        <div className="flex flex-col gap-6 items-center mb-10">
          {buttons.map((button, index) => (
            <Link key={index} href={button.url} className={buttonClassName}>
              <ButtonContent label={button.label} />
            </Link>
          ))}
        </div>
      )}
      {source && (
        <div className={bodyClassName}>
          <Markdown {...source} />
        </div>
      )}
      {banners.length > 0 && (
        <ul className="flex gap-2 flex-wrap justify-center max-w-5xl mx-auto">
          {banners.map((banner, index) => (
            <li key={index}>
              <Link
                className="flex items-center gap-4 px-5 py-3 rounded-md"
                href={banner.url}
              >
                {/* eslint-disable-next-line @next/next/no-img-element -- 管理画面でアップロードした画像（/media/）は画像最適化の対象にできない */}
                <img
                  className="h-[63px] w-auto"
                  src={banner.image}
                  alt={banner.alt}
                />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}
