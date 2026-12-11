# Local development against a real Musecat server

The goal is a working Sign in with Musecat login against a real deployment (default issuer `https://db-dev.musecat.app`, consent page on `https://preview.musecat.app`), not only passing fixture tests. You do not need to install Musecat.

## Localhost, without HTTPS

1. Run `python3 scripts/init-env.py`. Keep `PARTNER_ORIGIN=http://localhost:8088` (or `http://127.0.0.1:8088`; use one exact origin consistently).
2. Run `docker compose up -d --build` and open **http://localhost:8088**.
3. Send `/onboarding.json` to the Musecat operator. It declares a **development** client (`development: true`) with the exact loopback callback. Tell the operator which Musecat accounts should be in `allowed_user_ids`.
4. Put the issued secret in `MUSECAT_CLIENT_SECRET`, recreate the containers (`docker compose up -d --build --force-recreate`) and sign in with one of the allowed accounts.

Musecat never calls the sample server directly: the browser carries the authorization response, and the sample calls Musecat. That is why a loopback callback works and no tunnel is needed. Loopback HTTP is accepted only for development clients; production clients need exact HTTPS callbacks and a `policy_uri`.

## Fixed HTTPS origin

Use a real domain (see the README's Caddy option) when you test as a production-shaped client. `/onboarding.json` then includes `logo_uri`, `policy_uri` and `tos_uri` pointing at this sample's own pages; replace them with your service's pages before going live. Changing the origin changes the callback: send the updated registration, and users consent again.

## Validation levels

- `python -m unittest discover -s tests`: reproducible protocol tests with mocked Musecat responses; this does not prove a real login.
- Real login against the deployment: consent, callback, ID token and UserInfo verification, each read endpoint, a second login that skips consent while the app is still connected, and sign-out revocation (the next login asks for consent again).

한국어: 뮤즈캣을 설치하지 않고 실제 서버로 로그인을 시험하는 절차입니다. 개발 클라이언트는 `http://localhost:8088/oidc/callback` 같은 루프백 HTTP 콜백을 쓸 수 있고, 뮤즈캣이 예제 서버로 직접 요청하지 않으므로 터널이 필요 없습니다. `/onboarding.json`을 운영자에게 보내고, 테스트할 계정을 `allowed_user_ids`에 넣어 달라고 하세요. 운영 클라이언트는 정확한 HTTPS 콜백과 `policy_uri`가 필요합니다. 로컬 테스트 통과와 실제 로그인 확인은 구분합니다.

日本語: Musecat をインストールせずに実サーバーでログインを試す手順です。開発クライアントは `http://localhost:8088/oidc/callback` のようなループバック HTTP コールバックを使え、Musecat がサンプルサーバーへ直接リクエストしないためトンネルは不要です。`/onboarding.json` を運営者に送り、テストするアカウントを `allowed_user_ids` に追加するよう依頼してください。本番クライアントには正確な HTTPS コールバックと `policy_uri` が必要です。ローカルテストの合格と実際のログイン確認は区別します。
