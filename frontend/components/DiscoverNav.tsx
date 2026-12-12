import { useState } from "react";
import Link from "next/link";
import clsx from "clsx";
import { Icon } from "@iconify/react";
import { DiscoverLink } from "api/@types";
import { Props } from "pages/discover";
import { isExternal, menuHref } from "lib/site";
import { splitDiscoverNav } from "lib/discover-nav";
import { pagesPath } from "lib/$path";
import AllBadge from "public/all-badge.svg";
import Issuer from "public/issuer.svg";
import Category from "public/category.svg";
import Framework from "public/framework.svg";

const topLevelClass =
  "inline-flex items-center gap-2 text-base font-bold -ml-3 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100";

/** サイドメニューのリンク（管理画面の「5-2 固定ページ・フッターの編集」で、先頭か最後に出すと決めたもの） */
function DiscoverLinkItem({
  link,
  onClick,
}: {
  link: DiscoverLink;
  onClick?(): void;
}) {
  const external = isExternal(link);
  return (
    <li>
      <Link
        className={topLevelClass}
        href={menuHref(link)}
        onClick={onClick}
        {...(external && { target: "_blank", rel: "noopener noreferrer" })}
      >
        <Icon
          className="size-[1.125rem]"
          icon={external ? "mdi:open-in-new" : "mdi:file-document-outline"}
          aria-hidden
        />
        {link.title}
      </Link>
    </li>
  );
}

export default function DiscoverNav(
  props: Props & {
    onClick?(): void;
    className?: string;
  },
) {
  const [isFrameworkExpanded, setIsFrameworkExpanded] = useState(false);
  const [expandedConsumers, setExpandedConsumers] = useState<
    Record<string, boolean>
  >({});

  const toggleConsumer = (consumerId: string) => {
    setExpandedConsumers((prev) => ({
      ...prev,
      [consumerId]: !prev[consumerId],
    }));
  };

  // 目立たせるカテゴリは「カテゴリ」の一覧から外し、単独の項目として出す（管理画面の「6-1 カテゴリの設定」）
  const { topLinks, bottomLinks, categories, featuredCategories } =
    splitDiscoverNav(props);
  const isCurrentCategory = (id: number) =>
    props.type === "category" && props.portalCategory.portal_category_id === id;

  return (
    <nav className={props.className}>
      <ul className="flex flex-col gap-2">
        {topLinks.map((link) => (
          <DiscoverLinkItem
            key={`${link.title}:${link.slug ?? link.url}`}
            link={link}
            onClick={props.onClick}
          />
        ))}
        <li>
          <Link
            className={clsx(
              topLevelClass,
              props.type === "all" && "text-primary-700",
            )}
            href={pagesPath.discover.$url({ query: { by: "all" } })}
            onClick={props.onClick}
          >
            <AllBadge
              className={clsx(
                "size-[1.125rem]",
                props.type === "all" && "stroke-primary-700",
              )}
              alt=""
            />
            すべてのコース
          </Link>
        </li>
        <li>
          <Link
            className="inline-flex items-center gap-2 text-base font-bold -ml-3 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100"
            href={pagesPath.discover.$url({
              query: {
                by: "issuer",
                issuer_id: String(props.issuers[0].issuer_id),
              },
            })}
            onClick={props.onClick}
          >
            <Issuer className="size-[1.125rem]" alt="" />
            コース提供者
          </Link>
          <ul className="flex flex-col">
            {props.issuers.map((issuer) => (
              <li key={issuer.issuer_id}>
                <Link
                  className={clsx(
                    "inline-flex text-sm text-gray-700 ml-4 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100",
                    props.type === "issuer" &&
                      props.issuer.issuer_id === issuer.issuer_id &&
                      "text-primary-700 font-bold",
                  )}
                  href={pagesPath.discover.$url({
                    query: {
                      by: "issuer",
                      issuer_id: String(issuer.issuer_id),
                    },
                  })}
                  onClick={props.onClick}
                >
                  {issuer.name}
                </Link>
              </li>
            ))}
          </ul>
        </li>
        {categories.length > 0 && (
          <li>
            <Link
              className={topLevelClass}
              href={pagesPath.discover.$url({
                query: {
                  by: "category",
                  portal_category_id: String(categories[0].portal_category_id),
                },
              })}
              onClick={props.onClick}
            >
              <Category className="size-[1.125rem]" alt="" />
              カテゴリ
            </Link>
            <ul className="flex flex-col">
              {categories.map((portalCategory) => (
                <li key={portalCategory.portal_category_id}>
                  <Link
                    className={clsx(
                      "inline-flex text-sm text-gray-700 ml-4 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100",
                      props.type === "category" &&
                        props.portalCategory.portal_category_id ===
                          portalCategory.portal_category_id &&
                        "text-primary-700 font-bold",
                    )}
                    href={pagesPath.discover.$url({
                      query: {
                        by: "category",
                        portal_category_id: String(
                          portalCategory.portal_category_id,
                        ),
                      },
                    })}
                    onClick={props.onClick}
                  >
                    {portalCategory.name}
                  </Link>
                </li>
              ))}
            </ul>
          </li>
        )}
        {featuredCategories.map((portalCategory) => (
          <li key={portalCategory.portal_category_id}>
            <Link
              className={clsx(
                topLevelClass,
                isCurrentCategory(portalCategory.portal_category_id) &&
                  "text-primary-700",
              )}
              href={pagesPath.discover.$url({
                query: {
                  by: "category",
                  portal_category_id: String(portalCategory.portal_category_id),
                },
              })}
              onClick={props.onClick}
            >
              <Category className="size-[1.125rem]" alt="" />
              {portalCategory.name}
            </Link>
          </li>
        ))}
        {props.showFrameworks && (
          <li
            className={clsx(
              props.type === "framework" &&
                [
                  /* TODO 選択時の見た目を用意して */
                ],
            )}
          >
            <div
              className="inline-flex items-center gap-2 text-base font-bold -ml-3 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100 cursor-pointer"
              onClick={() => setIsFrameworkExpanded(!isFrameworkExpanded)}
            >
              <span className="text-xs mr-1">
                {isFrameworkExpanded ? "▼" : "▶"}
              </span>
              <Framework className="size-[1.125rem]" alt="" />
              教員育成指標
            </div>
            {isFrameworkExpanded && (
              <ul className="flex flex-col">
                {props.consumers.map((consumer) => (
                  <li key={consumer.consumer_id}>
                    <div
                      className="text-xs ml-7 mt-3 mb-1 text-gray-600 font-bold cursor-pointer hover:text-gray-800 inline-flex items-center"
                      onClick={() =>
                        toggleConsumer(String(consumer.consumer_id))
                      }
                    >
                      <span className="mr-2 text-xs">
                        {expandedConsumers[consumer.consumer_id] ? "▼" : "▶"}
                      </span>
                      {consumer.name}
                    </div>
                    {expandedConsumers[consumer.consumer_id] && (
                      <ul className="mb-2">
                        {props.frameworks[consumer.consumer_id].map(
                          (framework) => (
                            <li key={framework.framework_id}>
                              <Link
                                className={clsx(
                                  "inline-flex text-sm text-gray-700 ml-4 pl-3 pr-5 py-1.5 rounded-full hover:bg-gray-100",
                                  props.type === "framework" &&
                                    props.consumer.consumer_id ===
                                      consumer.consumer_id &&
                                    props.framework.framework_id ===
                                      framework.framework_id &&
                                    "text-primary-700 font-bold",
                                )}
                                href={pagesPath.discover.$url({
                                  query: {
                                    by: "framework",
                                    consumer_id: String(consumer.consumer_id),
                                    framework_id: String(
                                      framework.framework_id,
                                    ),
                                  },
                                })}
                                onClick={props.onClick}
                              >
                                {framework.name}
                              </Link>
                            </li>
                          ),
                        )}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </li>
        )}
        {bottomLinks.map((link) => (
          <DiscoverLinkItem
            key={`${link.title}:${link.slug ?? link.url}`}
            link={link}
            onClick={props.onClick}
          />
        ))}
      </ul>
    </nav>
  );
}
