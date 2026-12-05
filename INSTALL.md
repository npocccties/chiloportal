# インストール方法

## 実行環境
* Docker
* Docker Compose (v2)

## 新規構築時

1. git clone https://github.com/npocccties/chiloportal.git
2. chiloportal/backend/.env 用意 (本番用)
3. chiloportal/backend/nginx.conf 用意 (本番用)
4. chiloportal/frontend/.env や 静的コンテンツを用意 (本番用)
   * 実行時に必要な環境変数（JWT_VERIFICATION_KEY_BASE64・REVALIDATE_SECRET）は chiloportal/frontend/.env.runtime に用意 (本番用)
5. sudo chmod 755 chiloportal/deploy.sh
6. chiloportal/deploy.sh ( ← フロントエンドのdocker ビルドも実行）
※ 各 env  や 静的コンテンツがない場合は，停止 or デフォルト設定で実行

## バックエンド設定更新時

1. /backend/.env 更新
2. chiloportal/backend/server_restart.sh

## フロントエンド設定更新時

1. /frontend/.env や 静的コンテンツを更新
2. chiloportal/backend/build.sh

## バッジのインポート時

管理画面の「2-2 バッジの手動取り込み」で、バッジの URL を入れるか CSV をアップロードして取り込みます（`backend/README.md` の「バッジの取り込み」）。取り込んだバッジの画像はすぐに表示されるので、フロントエンドを作り直す必要はありません。

Moodle にプラグイン local_chiloportal を入れると、候補の一覧からの取り込みや、変わったバッジの再取り込み、Moodle で無効・削除されたバッジの非表示を、ポータルが自動で行います（`backend/README.md` の「Moodle との連携」）。

