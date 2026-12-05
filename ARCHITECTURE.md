# アーキテクチャの概要

## 全体構成

![アーキテクチャの構成図](docs/assets/arch.png)

## フレームワーク

### フロントエンド

#### [Next.js](https://nextjs.org/)

ウェブアプリケーションフレームワーク。

#### [Tailwind CSS](https://tailwindcss.com/)

CSSフレームワーク。

#### [Jumpu UI](https://github.com/tuqulore/jumpu-ui)

CSSフレームワークと協調するUIフレームワーク。一貫性のある見た目の実装に使用。

#### [Headless UI](https://headlessui.com/)

CSSフレームワークあるいはUIフレームワークと協調するヘッドレスUIフレームワーク。動的な振る舞いの実装に使用。

#### [Iconify](https://iconify.design/)

アイコンフレームワーク。

### バックエンド

#### [Django](https://www.djangoproject.com/)

Pythonで実装されたWebアプリケーションフレームワーク。
主に、Django REST framework を使用しバックエンドAPIを実装している。

## DBスキーマの全体像

![DBスキーマの全体像](docs/assets/db_schema.png)

## DBテーブル定義

テーブル定義はマイグレーションで管理しています：[backend/chiloportal/migrations/](backend/chiloportal/migrations/)（モデルは [backend/chiloportal/models.py](backend/chiloportal/models.py)）


## APIドキュメント

[OpenAPI仕様に準拠した仕様書](https://github.com/npocccties/chiloportal/blob/main/backend/doc/openapi.yaml)を参照してください。

## Code Map

### frontend

#### frontend ([code](https://github.com/npocccties/chiloportal/tree/main/frontend), [docs](https://github.com/npocccties/chiloportal/tree/main/frontend#readme))

フロントエンドアプリケーションを提供するサーバー。[Next.js](https://nextjs.org/)で実行。

#### frontend/components ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/components))

Reactコンポーネント。

#### frontend/contents ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/contents))

静的なページとして表示するマークダウンファイル。詳細は[こちら](https://github.com/npocccties/chiloportal/tree/main/frontend#contentsmd-%E3%81%82%E3%82%8B%E3%81%84%E3%81%AF-overridescontentsmd)を参照してください。

#### frontend/lib ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/lib))

ユーティリティやヘルパー関数。補助的な機能の提供。

#### frontend/mocks ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/mocks))

バックエンドモックサーバー。[MSW](https://mswjs.io/)で実行。

#### frontend/overrides ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/overrides))

静的コンテンツの上書き。詳細は[こちら](https://github.com/npocccties/chiloportal/tree/main/frontend#%E4%B8%8A%E6%9B%B8%E3%81%8D)を参照してください。

#### frontend/pages ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/pages))

データフェッチ関数とReactコンポーネントをもとに作られる実体とそれらのルーティング。

#### frontend/posts ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/posts))

おしらせとして表示するマークダウンファイル。詳細は[こちら](https://github.com/npocccties/chiloportal/tree/main/frontend#postsmd-%E3%81%82%E3%82%8B%E3%81%84%E3%81%AF-overridespostsmd)を参照してください。

#### frontend/public ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/public))

画像など静的ファイルの提供。バッジ、コンシューマー、ポータルカテゴリーの画像を追加するには[バッジのインポート](https://github.com/npocccties/chiloportal/blob/main/INSTALL.md#%E3%83%90%E3%83%83%E3%82%B8%E3%81%AE%E3%82%A4%E3%83%B3%E3%83%9D%E3%83%BC%E3%83%88%E6%99%82)をおこなってください。

#### frontend/schemas ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/schemas))

[JSON Schema](https://json-schema.org/)。バリデーションに使用。

#### frontend/styles ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/styles))

スタイルシート。

#### frontend/templates ([code](https://github.com/npocccties/chiloportal/tree/main/frontend/templates))

[Atomic Design MethodologyにおけるTemplates](https://atomicdesign.bradfrost.com/chapter-2/#templates)。Reactコンポーネント。

### backend

#### backend/chiloportal/admin.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/admin.py))

* Django の管理画面で DB に対して編集を行うことが出来るが、その対象を定義。
* models.py の中のクラスを指定。

#### backend/chiloportal/admin_menu.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/admin_menu.py))

管理画面のメニュー（番号付きの分類と項目名、開いた画面に出す説明）と、トップの「やること」を定義。メニュー・見出し・パンくずのテンプレートは `templates/admin/` にある。

#### backend/chiloportal/apps.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/apps.py))

アプリケーション構成を定義。

#### backend/chiloportal/enums.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/enums.py))

列挙型を定義。

#### backend/chiloportal/exceptions.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/exceptions.py))

例外クラスを定義。

#### backend/chiloportal/importer.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/importer.py))

バッジの取り込みの本体（Moodle のバッジの JSON からバッジ・スタンプ・クライテリアを登録する）と、管理画面からの取り込みの依頼・処理を定義。

#### backend/chiloportal/management/commands/import_badge.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/management/commands/import_badge.py))

バッジを1つ取り込むコマンドを定義（本体は importer.py）。

#### backend/chiloportal/management/commands/import_worker.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/management/commands/import_worker.py))

管理画面からの取り込みの依頼を順に処理するコマンドを定義（取り込みのコンテナ `worker` で動かす）。Moodle の定期の問い合わせも、時刻になったら依頼に入れる。

#### backend/chiloportal/moodle_sync.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/moodle_sync.py))

Moodle との連携を定義。Moodle のプラグイン local_chiloportal からバッジの一覧を受け取り、候補の一覧、再取り込み、Moodle で無効・削除されたバッジの非表示を行う。

#### backend/chiloportal/tokens.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/tokens.py))

Moodle のトークンの暗号化を定義（鍵は環境変数 `MOODLE_TOKEN_KEY`）。

#### backend/chiloportal/models.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/models.py))

DBテーブル定義で示した各テーブルとのデータのやりとりを行うクラス群を定義。

#### backend/chiloportal/responses.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/responses.py))

各APIのレスポンスを定義。

#### backend/chiloportal/swagger.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/swagger.py))

SwaggerUI 用のパラメータを定義。

#### backend/chiloportal/urls.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/urls.py))

下記のURLディスパッチャを定義。
* openapi.yaml（Chiloportal の OpenAPI を記載）
* SwaggerUI

#### backend/chiloportal/utils.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/utils.py))

ユーティリティクラスを定義。

#### backend/chiloportal/views ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/views))

[Chiloportal の OpenAPI](https://github.com/npocccties/chiloportal/tree/main/backend/doc/openapi.yaml) に記載された各APIのリクエストハンドラーを定義。

#### backend/chiloportal/tests ([code](https://github.com/npocccties/chiloportal/tree/main/backend/chiloportal/tests))

単体テストコードを定義。

#### backend/project/asgi.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/project/asgi.py))

ASGIを定義。

#### backend/project/settings.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/project/settings.py))

* Django の動作設定。
* 環境変数はここで受け渡している。

#### backend/project/urls.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/project/urls.py))

下記のURLディスパッチャを定義。
* Django の管理画面
* Chiloportal

#### backend/project/wsgi.py ([code](https://github.com/npocccties/chiloportal/tree/main/backend/project/wsgi.py))

WSGIを定義。

### docs/assets ([code](https://github.com/npocccties/chiloportal/tree/main/docs/assets))

ドキュメント用の図の画像など静的ファイルのためのディレクトリ。
