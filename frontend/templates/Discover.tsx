import { Fragment } from "react";
import clsx from "clsx";
import Link, { LinkProps } from "next/link";
import { Icon } from "@iconify/react";
import {
  Disclosure,
  DisclosureButton,
  DisclosurePanel,
} from "@headlessui/react";
import Breadcrumbs from "components/Breadcrumbs";
import Container from "components/Container";
import {
  Props,
  AllBadges,
  IssuerBadges,
  CategoryBadges,
  FrameworkBadges,
} from "pages/discover";
import { pagesPath } from "lib/$path";
import Pagination from "components/Pagination";
import WisdomBadgesItem from "components/WisdomBadgesItem";
import SortLinks from "components/SortLinks";
import { Sort } from "lib/sort";

/** 該当するバッジがないときの表示（#4） */
function NoBadges() {
  return (
    <p className="jumpu-card pl-4 pr-6 py-3 bg-primary-50 mb-10 flex gap-3 items-center">
      <Icon className="inline text-2xl" icon="mdi:information-outline" />
      該当するバッジはありません。
    </p>
  );
}

function BadgeList({
  badges,
  handleHref,
}: {
  badges: AllBadges["badges"];
  handleHref: (page: number) => LinkProps["href"];
}) {
  if (badges.badges.length === 0) return <NoBadges />;
  return (
    <>
      <ul className="mb-10">
        {badges.badges.map((badge) => (
          <li key={badge.badges_id}>
            <WisdomBadgesItem wisdomBadges={badge} />
          </li>
        ))}
      </ul>
      <Pagination
        className="justify-center"
        totalCount={badges.total_count}
        start={badges.start}
        end={badges.end}
        handleHref={handleHref}
      />
    </>
  );
}

function All(props: AllBadges) {
  const sort = props.badges.sort;
  const handleHref = (page: number) =>
    pagesPath.discover.$url({ query: { by: "all", p: String(page), sort } });
  const handleSortHref = (sort: Sort) =>
    pagesPath.discover.$url({ query: { by: "all", sort } });
  return (
    <>
      <h2 className="text-2xl font-bold mb-4">すべてのコース</h2>
      <SortLinks className="mb-6" current={sort} handleHref={handleSortHref} />
      <BadgeList badges={props.badges} handleHref={handleHref} />
    </>
  );
}

function Issuer(props: IssuerBadges) {
  const currentSort = props.badges.sort;
  const handleHref = (page: number) =>
    pagesPath.discover.$url({
      query: {
        by: "issuer",
        issuer_id: String(props.issuer.issuer_id),
        p: String(page),
        sort: currentSort,
      },
    });
  const handleSortHref = (sort: Sort) =>
    pagesPath.discover.$url({
      query: {
        by: "issuer",
        issuer_id: String(props.issuer.issuer_id),
        sort,
      },
    });
  return (
    <>
      <header className="mb-2">
        <p className="text-sm mb-2">コース提供者</p>
        <h2 className="text-2xl font-bold">{props.issuer.name}</h2>
      </header>
      <Link
        className="jumpu-outlined-button mb-8"
        href={pagesPath.issuers
          ._issuerId(String(props.issuer.issuer_id))
          .$url()}
      >
        {props.issuer.name}のページへ
      </Link>
      <SortLinks
        className="mb-6"
        current={currentSort}
        handleHref={handleSortHref}
      />
      <BadgeList badges={props.badges} handleHref={handleHref} />
    </>
  );
}

function Category(props: CategoryBadges) {
  const currentSort = props.badges.sort;
  const handleHref = (page: number) =>
    pagesPath.discover.$url({
      query: {
        by: "category",
        portal_category_id: String(props.portalCategory.portal_category_id),
        p: String(page),
        sort: currentSort,
      },
    });
  const handleSortHref = (sort: Sort) =>
    pagesPath.discover.$url({
      query: {
        by: "category",
        portal_category_id: String(props.portalCategory.portal_category_id),
        sort,
      },
    });
  return (
    <>
      <header className="mb-4">
        <p className="text-sm mb-2">カテゴリ</p>
        <h2 className="text-2xl font-bold">{props.portalCategory.name}</h2>
      </header>
      <SortLinks
        className="mb-6"
        current={currentSort}
        handleHref={handleSortHref}
      />
      <BadgeList badges={props.badges} handleHref={handleHref} />
    </>
  );
}

function Framework(props: FrameworkBadges) {
  return (
    <>
      <header className="mb-2">
        <p className="text-sm mb-2">
          教員育成指標<span aria-hidden>｜</span>
          {props.consumer.name}
        </p>
        <h2 className="text-2xl font-bold">{props.framework.name}</h2>
        <a
          className="text-xs"
          href={props.framework.url}
          target="_blank"
          rel="noopener noreferrer"
        >
          <span className="underline">{props.consumer.name}教員育成指標</span>
          （PDF・外部リンク）
        </a>
      </header>
      <nav className="jumpu-tabs text-sm mb-6 overflow-x-auto">
        {/* TODO: jumpu-tabs が navigation role に対応したら追従して */}
        <ul role="tablist">
          {props.stages.map((stage) => (
            <li
              role="tab"
              key={stage.stage_id}
              aria-selected={stage.stage_id === props.stage?.stage_id}
              className={clsx({
                ["!text-black !border-black"]:
                  stage.stage_id === props.stage?.stage_id,
              })}
            >
              <Link
                href={pagesPath.discover.$url({
                  query: {
                    by: "framework",
                    consumer_id: String(props.consumer.consumer_id),
                    framework_id: String(props.framework.framework_id),
                    stage_id: String(stage.stage_id),
                  },
                })}
              >
                {stage.name}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {props.field.field1.length === 0 && <NoBadges />}
      <div>
        {props.field.field1.map(({ field1_name, field2 }, field1Index) => (
          <Disclosure key={field1Index}>
            {({ open }) => (
              <>
                <DisclosureButton
                  className={clsx(
                    "flex justify-between items-center w-full hover:bg-gray-100 p-4 border-gray-300",
                    !open && "border-b",
                  )}
                >
                  {field1_name}
                  <Icon
                    className={clsx("transition", open && "rotate-180")}
                    icon="fa6-solid:chevron-down"
                  />
                </DisclosureButton>
                <DisclosurePanel className="pb-4 border-b border-gray-300">
                  {field2.map(({ field2_name, field3 }, field2Index) => (
                    <Fragment key={field2Index}>
                      <h3 className="text-sm mx-4 pt-4 pb-2 mb-4 border-b border-dashed border-gray-300">
                        {field2_name}
                      </h3>
                      {field3.map(({ field_id, field3_name }) => (
                        <Fragment key={field_id}>
                          <h4 className="text-xs font-bold px-4 my-4">
                            {field3_name}
                          </h4>
                          <ul className="px-2">
                            {props.badges[field_id].map((badge) => (
                              <li key={badge.badges_id}>
                                <WisdomBadgesItem wisdomBadges={badge} />
                              </li>
                            ))}
                          </ul>
                        </Fragment>
                      ))}
                    </Fragment>
                  ))}
                </DisclosurePanel>
              </>
            )}
          </Disclosure>
        ))}
      </div>
    </>
  );
}

export default function Discover({
  children,
  ...props
}: Props & { children: React.ReactNode }) {
  return (
    <Container>
      <Breadcrumbs
        className="mb-6"
        nodes={[{ name: "トップ", href: pagesPath.$url() }]}
        leaf="研修コースを探す"
      />
      <h1 className="text-3xl font-bold mb-8 border-b border-gray-300 pb-2">
        研修コースを探す
      </h1>
      <div
        className="md:grid gap-2"
        style={{
          gridTemplateAreas: `
    "aside article"
      `,
          gridTemplateColumns: "300px minmax(0, 1fr)",
        }}
      >
        <aside style={{ gridArea: "aside" }}>{children}</aside>
        <article style={{ gridArea: "article" }}>
          {props.type === "all" && <All {...props} />}
          {props.type === "issuer" && <Issuer {...props} />}
          {props.type === "category" && <Category {...props} />}
          {props.type === "framework" && <Framework {...props} />}
        </article>
      </div>
    </Container>
  );
}
