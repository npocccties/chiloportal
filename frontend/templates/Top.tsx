import Link from "next/link";
import Image from "next/image";
import { Props } from "pages";
import { pagesPath } from "lib/$path";
import { Icon } from "@iconify/react";
import Markdown from "components/Markdown";

/** トップページのボタン（「研修コースを探す」と同じ見た目） */
const buttonClassName =
  "jumpu-button bg-[#343d5e] text-white text-base md:text-xl font-bold w-80 md:w-96 py-[1em] rounded-full border-[3px] border-white relative inline-flex items-center justify-center";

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
        <div className="text-sm text-white [&_a]:underline [&_a]:underline-offset-4 [&_p]:mb-2">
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
