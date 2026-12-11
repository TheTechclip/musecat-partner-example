# Musecat Partner Example

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md)

読み取り専用の OpenID Connect 試験運用 **Musecat でログイン（Sign in with Musecat）** を動かして試せる **開発・テスト用サンプル**です。Python + Flask + SQLite、Docker Compose、任意の Caddy HTTPS、MIT ライセンス。シークレットをサーバーで保管する機密クライアントの学習用サンプルであり、OAuth/OIDC プロバイダーの実装ではありません。

Musecat アカウントでログインし、ID トークンと UserInfo を検証して、トークンはサーバーで暗号化して保管します。ユーザーが同意すると、プロフィール・ゲーム・お気に入り店舗・訪問概要・公開店舗の詳細を読み取ります。権限はすべて読み取り専用です。

> **廃止された機能:** 以前のバージョンはエコシステム草案（`account:access`、A/B 方向、双方向（Joint）連携、パートナーのゲーム記録、アカウント書き込みフォーム）を示していました。試験運用にはこれらがないため、サンプルからも削除しました。これらを含む最後のバージョンはコミット `83dc905` です。

## 権限とエンドポイント

| 権限 | アプリが受け取る値 | エンドポイント |
| --- | --- | --- |
| `openid`（必須） | アプリごとに異なる固定 `sub`。メールや Musecat ユーザー ID は含まない | ID トークン、`/oauth/userinfo` |
| `profile` | `preferred_username`、`nickname`、`picture`、`profile` リンク、`musecat_level`、`musecat_country` | `/oauth/userinfo`、`GET /developer/v1/me` |
| `games:read` | プレイしているゲーム | `GET /developer/v1/me/games` |
| `favorites:read` | ユーザーが並べた順のお気に入り店舗 | `GET /developer/v1/me/favorites` |
| `visits:read` | 店舗ごとの訪問回数・最終訪問日、国別合計（タイムラインは含まない） | `GET /developer/v1/me/visits` |
| `arcade:read` | 公開店舗の詳細（1 店舗ずつ） | `GET /developer/v1/arcade?id=` |

発行者（issuer）のプロトコルエンドポイント：`/.well-known/openid-configuration`、`/oauth/authorize`、`/oauth/token`、`/oauth/revoke`、`/oauth/userinfo`、`/oauth/jwks`。店舗の一括取得と周辺検索は試験運用 API にありません。

同意画面はすべて承認か拒否のみで、ユーザーの実際の値をプレビューします。同意した項目は Musecat の公開プロフィールで非公開でもアプリに共有されます。連携が続いている状態で同じ権限で再ログインすると同意画面は省略されます。トークンを 1 つ失効させるとすべての端末で承認全体が失効するため、サンプルはログアウトか別アカウントでのログイン時のみ失効させます。新しい権限を要求するか登録内容が変わると再度確認されます。

要求する権限は `MUSECAT_SCOPES` で選びます（既定値：6 つすべて）。`openid` を含み、アプリに登録された権限だけを指定できます。Musecat が要求より少ない権限を返した場合は、受け取った権限だけを使い、付与されなかった参照ボタンを無効にして不足する権限を表示します。

## 1. ローカルで実行

Docker Compose と初期化用の Python 3 が必要です。[実際の Musecat サーバーでのローカル開発](docs/local-development.md)も参照してください。

```sh
git clone https://github.com/TheTechclip/musecat-partner-example.git
cd musecat-partner-example
python3 scripts/init-env.py
docker compose up -d --build
```

スクリプトはランダムな `MUSECAT_CLIENT_ID`、セッションシークレット、暗号鍵を含む `.env` を作成し、既存の値は維持します。`.env` は Git と Docker ビルドから除外されます。**http://localhost:8088** を開いてください。既定の `PARTNER_ORIGIN=http://localhost:8088` は **開発用クライアント**（正確なループバック HTTP コールバック）でのみ使えます。旧 A/B/Joint サンプルの `.env` は書き換えないので、別名に移してからスクリプトを再実行してください。

固定ドメインを使う場合は DNS をサーバーに向け、`PARTNER_ORIGIN=https://your-domain.example` と `PARTNER_HOST=your-domain.example` を設定して `docker compose --profile https up -d --build` を実行します。既存の HTTPS プロキシがあれば Caddy なしで `app:8080` に転送できます。

## 2. アプリ登録

試験運用期間中は Musecat 運営者がクライアントを登録します（`MUSECAT_OAUTH_CLIENTS`）。セルフ登録はありません。

1. `/onboarding.json` を開きます。シークレットを除いた `MUSECAT_OAUTH_CLIENTS` の 1 項目です：`id`（= `MUSECAT_CLIENT_ID`）、`name`、`description`、正確な `redirect_uris`（`<PARTNER_ORIGIN>/oidc/callback`）、`scopes`（= `MUSECAT_SCOPES`）。
   - HTTPS オリジン：`logo_uri`、`policy_uri`（**本番クライアントでは必須**）、`tos_uri` も含まれます。サンプルが `/static/logo.svg`、`/privacy`、`/terms` で提供します。実サービスでは自社のページに置き換えてください。
   - ループバック HTTP オリジン：`development: true` と空の `allowed_user_ids` が含まれます。テストする Musecat アカウントを運営者に伝えてください。開発クライアントはそのアカウントでのみ動作します。
2. この JSON を Musecat 運営者に送ります。運営者がランダムなサーバーシークレットを追加してクライアントを設定します。
3. 受け取ったシークレットを `.env` の `MUSECAT_CLIENT_SECRET` に設定し、`docker compose up -d --build --force-recreate` でコンテナーを作り直します。シークレットはサーバーだけに保存し、Issue・スクリーンショット・フロントエンドコードに含めないでください。

後からコールバックや権限を変更するのも登録変更です。更新した JSON を送ると、ユーザーは再度同意します。

## 3. 試してみる

1. **Musecat でログイン** を選び、Musecat にログインしてプレビューを確認して続行します。
2. サンプルに戻ると、ニックネーム、プロフィール画像、レベル、国、プロフィールリンク（`profile`）、アプリ専用の `sub`、付与された権限が表示されます。
3. **プロフィール**、**ゲーム**、**お気に入り店舗**、**訪問概要** で `/developer/v1/me*` を呼び出します。お気に入りと訪問の **詳細** は `/developer/v1/arcade` を読みます（`arcade:read`）。店舗 ID を直接入力することもできます。
   - **周辺の店舗**（*パートナープレビュー限定*、`arcade:read`）はソウルの固定地点（半径 5 km）で `/developer/v1/arcades/nearby` を呼び出し、位置情報は要求しません。このエンドポイントは外部パートナー向けプレビュー環境にのみあります。それ以外のサーバーは 404 を返し、サンプルは短い案内を表示します。
4. **ログアウト**（`POST /logout`）するとローカルのアクセスはすぐに終了し、ワーカーが暗号化された永続キューでリフレッシュトークンを失効させ、失敗時は間隔を延ばして再試行します。Musecat からはログアウトしません。ワーカーを動かし続けてください。
5. 再ログインすると、ログアウトで連携が解除されたため Musecat が再度同意を求めます。連携が続いている間（例：10 分のローカルログインが期限切れになっただけの場合）は、同じ権限で再ログインすると同意画面なしで戻ります。

`/developer-openapi.json` で同梱の試験運用 API 仕様を確認できます。

## ログインの検証方法

- PKCE S256、セッションに結び付いた使い捨ての `state`・`nonce`。コード交換の前にコールバックの `iss` が `MUSECAT_ISSUER` と一致する必要があります。重複したコールバックパラメーターは拒否し、コールバック（拒否を含む）は再利用できません。
- Discovery メタデータは設定した発行者のエンドポイントと完全に一致する必要があります。
- ID トークンは RS256 で、`kid` が発行者の JWKS（RSA 2048 ビット以上）に存在し、`iss`、`aud`（Client ID と完全一致）、あれば `azp`、`iat`、`exp`（有効期間 10 分以下）、`nonce` を確認します。
- トークン応答は Bearer、`expires_in` が 600 以下、`scope` に `openid` を含み要求外の権限を含まないこと。
- UserInfo の `sub` は ID トークンの `sub` と一致し、`/developer/v1/me*` の応答も同じ `sub` である必要があります。
- 表示する値を制限します：プロフィール画像は発行者の `/oauth/picture/` のみ、プロフィールリンクは `MUSECAT_WEB_ORIGIN/p/…` のみ、レベルは整数、国は 2 文字のコード。
- ローカルのアカウントは発行者と `sub` のハッシュです。ニックネームやユーザー名で統合しません。トークンはサーバーで暗号化し、ブラウザーには送りません。
- ローカルログインは最長 10 分（トークンの期限を超えない）で、自動延長しません。Musecat が `invalid_token`（解除・期限切れ）を返すとローカルログインを終了します。
- トークン発行後に検証が失敗した場合、そのトークンを失効キューに入れます。

[実装](partner/oidc.py)と [PyJWT の検証 API](https://pyjwt.readthedocs.io/en/stable/api.html) を参照してください。

## エラーからの復旧

ブラウザー画面は原因と次の手順を翻訳して表示し、固定のエラーコードと HTTP ステータスを併記します：オリジンの不一致、Client・シークレット・権限の設定、コールバック不一致、検証失敗、期限切れのコード、同意拒否、付与されていない権限、存在しない店舗、リクエスト制限（上限付きの `Retry-After`）、終了したログイン、サービス障害。Musecat のエラー説明文は表示しません。`/onboarding.json`、`/developer-openapi.json`、`/health` は常に JSON で、ブラウザー向けルートも `?format=json` で JSON を返します。コールバックや認証コードを再利用しないでください。[復旧処理](partner/recovery.py)を参照してください。

## 構成と検証

| ファイル | 役割 |
| --- | --- |
| `partner/oidc.py` | ログイン、ID トークン・UserInfo 検証、セッション、読み取り専用 API 呼び出し |
| `partner/web.py` | ホーム、ログアウト、登録 JSON、ポリシーページ、API 仕様、言語 |
| `partner/common.py` | 試験運用の権限一覧、CSRF、発行者専用 HTTP クライアント、表示値の検証 |
| `partner/storage.py` | Fernet で暗号化した SQLite 台帳 |
| `partner/worker.py` | 指数バックオフで再試行する永続失効キュー |
| `partner/recovery.py` | 翻訳された復旧画面。JSON のエラーコードは変更しない |
| `partner/i18n.py` | 英語・韓国語・日本語の文言 |
| `partner/developer-openapi.json` | 試験運用 Developer API 仕様のスナップショット |

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
docker compose config --quiet
```

Docker は Python 3.13 を使います。ローカルテストには `requirements.txt` のパッケージが必要です。テスト範囲：PKCE・state・nonce の結び付け、ID トークンの拒否ケース、UserInfo・リソースの `sub` 確認、一部・超過の権限、設定の検証、各読み取りエンドポイント、店舗 ID の検証、ログアウト・期限切れ・失敗時のトークン失効、ワーカーのバックオフ、CSRF・Origin 確認、登録 JSON、言語選択、復旧画面、サンプルが呼ぶすべてのエンドポイントが仕様に含まれること。CI はテスト、Compose の検証、Docker ビルドを実行します。

デプロイ済みサーバーから仕様スナップショットを更新するには（YAML 変換は開発用で、実行時には不要）：

```sh
.venv/bin/pip install -r requirements-dev.txt
curl --fail --silent --show-error https://db-dev.musecat.app/developer/openapi.yaml -o /tmp/musecat-developer-openapi.yaml
.venv/bin/python scripts/update-api-schema.py /tmp/musecat-developer-openapi.yaml
.venv/bin/python -m unittest discover -s tests -v
```

現在のスナップショットは Backend Core `main`（`2b273c9`、`docs/developer-openapi.yaml`）から取得しました。正式な仕様は発行者の `/developer` と `/developer/sign-in-with-musecat.md` です。

## 実装の範囲

- 機密クライアント 1 つ。会員登録・パスワード・メールはなく、現在のログイン以外に実アカウントの情報を保管しません。
- シークレットの原文は環境変数にのみ置きます。保存するトークンと PKCE verifier は暗号化し、state の検索キーには SHA-256 を使います。`DATA_KEY`・`SESSION_SECRET` は再起動後も維持し、鍵をデータベースと一緒に公開しないでください。
- ログイン試行：5 分。ローカルログイン：10 分以下。失効キューは最大 30 日間、5 秒〜5 分間隔で再試行した後に破棄します。
- コールバック URL に短期間有効なコードが含まれるため、HTTP アクセスログは無効です。ログや分析ツールで収集しないでください。
- コード交換は再試行せず、HTTP 429 の後に参照を自動で繰り返しません。
