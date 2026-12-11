# Musecat Partner Example

[English](README.md) · [한국어](README.ko.md) · [日本語](README.ja.md)

읽기 전용 OpenID Connect 시범 운영인 **뮤즈캣으로 로그인(Sign in with Musecat)** 을 직접 실행해 보는 **개발·테스트용 예제**입니다. Python + Flask + SQLite, Docker Compose, 선택적 Caddy HTTPS, MIT 라이선스. 서버에서 시크릿을 보관하는 기밀 클라이언트의 학습용 예제이며 OAuth/OIDC 제공자 구현이 아닙니다.

뮤즈캣 계정으로 로그인하고 ID 토큰과 UserInfo를 검증한 뒤, 토큰은 서버에 암호화해 보관합니다. 사용자가 동의하면 프로필, 게임, 즐겨찾는 오락실, 방문 요약, 공개 오락실 상세를 읽습니다. 모든 권한은 읽기 전용입니다.

> **중단된 기능:** 이전 버전은 생태계 초안(`account:access`, A/B 방향, 양방향(Joint) 연결, 파트너 게임 전적, 계정 쓰기 폼)을 보여 줬습니다. 시범 운영에는 이 기능이 없어 예제에서도 모두 뺐습니다. 마지막으로 포함된 버전은 커밋 `83dc905`입니다.

## 권한과 엔드포인트

| 권한 | 앱이 받는 값 | 엔드포인트 |
| --- | --- | --- |
| `openid` (필수) | 앱마다 다른 고정 `sub`. 이메일·뮤즈캣 사용자 ID는 주지 않음 | ID 토큰, `/oauth/userinfo` |
| `profile` | `preferred_username`, `nickname`, `picture`, `profile` 링크, `musecat_level`, `musecat_country` | `/oauth/userinfo`, `GET /developer/v1/me` |
| `games:read` | 플레이하는 게임 목록 | `GET /developer/v1/me/games` |
| `favorites:read` | 사용자가 정한 순서의 즐겨찾는 오락실 | `GET /developer/v1/me/favorites` |
| `visits:read` | 오락실별 방문 횟수·최근 방문일, 국가별 합계 (타임라인 제외) | `GET /developer/v1/me/visits` |
| `arcade:read` | 공개 오락실 상세 (한 곳씩) | `GET /developer/v1/arcade?id=` |

발급자(issuer) 프로토콜 엔드포인트: `/.well-known/openid-configuration`, `/oauth/authorize`, `/oauth/token`, `/oauth/revoke`, `/oauth/userinfo`, `/oauth/jwks`. 전체 오락실 목록과 주변 오락실 조회는 시범 운영 API에 없습니다.

동의 화면은 전체 승인/거절만 있으며 사용자의 실제 값을 미리 보여 줍니다. 동의한 항목은 뮤즈캣 공개 프로필에서 비공개여도 앱에 공유됩니다. 앱 연결이 유지된 상태에서 같은 권한으로 다시 로그인하면 동의 화면을 건너뜁니다. 토큰 하나를 폐기하면 모든 기기의 승인 전체가 폐기되므로, 예제는 로그아웃이나 다른 계정 로그인 때만 폐기합니다. 새 권한을 요청하거나 등록 정보가 바뀌면 다시 묻습니다.

요청할 권한은 `MUSECAT_SCOPES`로 고릅니다(기본값: 여섯 개 전부). `openid`를 포함해야 하고 앱에 등록된 권한만 넣을 수 있습니다. 뮤즈캣이 요청보다 적은 권한을 돌려주면 받은 권한만 사용하고, 받지 못한 조회 버튼은 비활성화하고 빠진 권한을 표시합니다.

## 1. 로컬 실행

Docker Compose와 초기화용 Python 3가 필요합니다. [실제 뮤즈캣 서버로 로컬 개발하기](docs/local-development.md)도 참고하세요.

```sh
git clone https://github.com/TheTechclip/musecat-partner-example.git
cd musecat-partner-example
python3 scripts/init-env.py
docker compose up -d --build
```

스크립트가 임의의 `MUSECAT_CLIENT_ID`, 세션 시크릿, 암호화 키를 넣은 `.env`를 만들며 기존 값은 유지합니다. `.env`는 Git과 Docker 빌드에서 제외됩니다. **http://localhost:8088** 을 여세요. 기본값 `PARTNER_ORIGIN=http://localhost:8088`은 **개발용 클라이언트**(정확한 루프백 HTTP 콜백)에서만 쓸 수 있습니다. 예전 A/B/Joint 예제의 `.env`는 덮어쓰지 않으니 다른 이름으로 옮긴 뒤 스크립트를 다시 실행하세요.

고정 도메인을 쓰려면 DNS를 서버로 연결하고 `PARTNER_ORIGIN=https://your-domain.example`, `PARTNER_HOST=your-domain.example`을 설정한 뒤 `docker compose --profile https up -d --build`를 실행하세요. 이미 HTTPS 프록시가 있다면 Caddy 없이 `app:8080`으로 연결하면 됩니다.

## 2. 앱 등록

시범 운영 기간에는 뮤즈캣 운영자가 클라이언트를 등록합니다(`MUSECAT_OAUTH_CLIENTS`). 셀프 등록은 없습니다.

1. `/onboarding.json`을 엽니다. 시크릿을 뺀 `MUSECAT_OAUTH_CLIENTS` 항목 하나입니다: `id`(= `MUSECAT_CLIENT_ID`), `name`, `description`, 정확한 `redirect_uris`(`<PARTNER_ORIGIN>/oidc/callback`), `scopes`(= `MUSECAT_SCOPES`).
   - HTTPS 주소: `logo_uri`, `policy_uri`(**운영 클라이언트 필수**), `tos_uri`도 들어갑니다. 예제가 `/static/logo.svg`, `/privacy`, `/terms`로 제공하며, 실제 서비스는 자체 페이지로 바꾸세요.
   - 루프백 HTTP 주소: `development: true`와 빈 `allowed_user_ids`가 들어갑니다. 테스트할 뮤즈캣 계정을 운영자에게 알려 주세요. 개발 클라이언트는 그 계정에서만 동작합니다.
2. 이 JSON을 뮤즈캣 운영자에게 보냅니다. 운영자가 임의의 서버 시크릿을 넣어 클라이언트를 설정합니다.
3. 받은 시크릿을 `.env`의 `MUSECAT_CLIENT_SECRET`에 넣고 `docker compose up -d --build --force-recreate`로 컨테이너를 다시 만드세요. 시크릿은 서버에만 두고 이슈·스크린샷·프론트엔드 코드에 넣지 마세요.

나중에 콜백이나 권한을 바꾸는 것도 등록 변경입니다. 수정한 JSON을 보내면 사용자는 다시 동의합니다.

## 3. 사용해 보기

1. **뮤즈캣으로 로그인** 을 누르고 뮤즈캣에 로그인한 뒤 미리보기를 확인하고 계속합니다.
2. 예제로 돌아오면 닉네임, 프로필 이미지, 레벨, 국가, 프로필 링크(`profile` 권한), 앱 전용 `sub`, 받은 권한이 보입니다.
3. **프로필**, **게임**, **즐겨찾는 오락실**, **방문 요약** 버튼으로 `/developer/v1/me*`를 호출합니다. 즐겨찾기·방문 목록의 **상세** 는 `/developer/v1/arcade`를 읽습니다(`arcade:read`). 오락실 ID를 직접 입력해도 됩니다.
   - **주변 오락실**(*파트너 프리뷰 전용*, `arcade:read`)은 서울의 고정 지점(반경 5km)으로 `/developer/v1/arcades/nearby`를 호출하며 위치 정보를 요청하지 않습니다. 이 엔드포인트는 외부 파트너 프리뷰 환경에만 있습니다. 다른 서버는 404를 돌려주고, 예제는 짧은 안내만 표시합니다.
4. **로그아웃**(`POST /logout`)하면 로컬 접근이 즉시 끝나고, 작업자(worker)가 암호화된 영구 대기열로 리프레시 토큰을 폐기하며 실패하면 간격을 늘려 재시도합니다. 뮤즈캣에서는 로그아웃되지 않습니다. worker를 계속 실행하세요.
5. 다시 로그인하면, 로그아웃으로 앱 연결이 끊겼으므로 뮤즈캣이 다시 동의를 묻습니다. 연결이 유지된 동안(예: 10분 로컬 로그인이 만료만 된 경우)에는 같은 권한으로 다시 로그인하면 동의 화면 없이 돌아옵니다.

`/developer-openapi.json`에서 함께 들어 있는 시범 API 명세를 볼 수 있습니다.

## 로그인 검증 방식

- PKCE S256, 세션에 묶인 일회용 `state`·`nonce`. 코드 교환 전에 콜백의 `iss`가 `MUSECAT_ISSUER`와 같아야 합니다. 중복 콜백 파라미터는 거부하고, 콜백(거절 포함)은 재사용할 수 없습니다.
- Discovery 메타데이터가 설정한 발급자의 엔드포인트와 정확히 같아야 합니다.
- ID 토큰은 RS256이고 `kid`가 발급자 JWKS(RSA 2048비트 이상)에 있어야 하며, `iss`, `aud`(정확히 Client ID), 있으면 `azp`, `iat`, `exp`(수명 10분 이하), `nonce`를 확인합니다.
- 토큰 응답은 Bearer, `expires_in` 600 이하, `scope`에 `openid`가 있고 요청 밖의 권한이 없어야 합니다.
- UserInfo의 `sub`가 ID 토큰의 `sub`와 같아야 하며, `/developer/v1/me*` 응답도 같은 `sub`여야 합니다.
- 화면에 표시하는 값을 제한합니다: 프로필 이미지는 발급자 `/oauth/picture/`만, 프로필 링크는 `MUSECAT_WEB_ORIGIN/p/…`만, 레벨은 정수, 국가는 두 글자 코드.
- 로컬 계정은 발급자+`sub` 해시입니다. 닉네임·아이디로 계정을 합치지 않습니다. 토큰은 서버에 암호화해 두고 브라우저로 보내지 않습니다.
- 로컬 로그인은 최대 10분(토큰 만료보다 길지 않음)이며 자동 연장하지 않습니다. 뮤즈캣이 `invalid_token`(해제·만료)을 돌려주면 로컬 로그인을 끝냅니다.
- 토큰을 받은 뒤 검증에 실패하면 그 토큰을 폐기 대기열에 넣습니다.

[구현](partner/oidc.py), [PyJWT 검증 API](https://pyjwt.readthedocs.io/en/stable/api.html)를 참고하세요.

## 오류 복구

브라우저 화면은 원인과 다음 할 일을 번역해 보여 주고, 고정 오류 코드와 HTTP 상태를 함께 표시합니다: 잘못된 주소, Client·시크릿·권한 설정, 콜백 불일치, 검증 실패, 만료된 코드, 동의 거절, 받지 않은 권한, 없는 오락실, 요청 제한(범위를 제한한 `Retry-After`), 끝난 로그인, 서비스 장애. 뮤즈캣의 오류 설명 문구는 표시하지 않습니다. `/onboarding.json`, `/developer-openapi.json`, `/health`는 항상 JSON이고, 브라우저 경로도 `?format=json`이면 JSON으로 답합니다. 콜백이나 인증 코드를 재사용하지 마세요. [복구 처리](partner/recovery.py)를 참고하세요.

## 구조와 검증

| 파일 | 역할 |
| --- | --- |
| `partner/oidc.py` | 로그인, ID 토큰·UserInfo 검증, 세션, 읽기 전용 API 호출 |
| `partner/web.py` | 홈, 로그아웃, 등록 JSON, 정책 페이지, API 명세, 언어 |
| `partner/common.py` | 시범 권한 목록, CSRF, 발급자 전용 HTTP 클라이언트, 표시값 검증 |
| `partner/storage.py` | Fernet 암호화 SQLite 저장소 |
| `partner/worker.py` | 지수 백오프로 재시도하는 영구 폐기 대기열 |
| `partner/recovery.py` | 번역된 복구 화면, JSON 오류 코드는 그대로 유지 |
| `partner/i18n.py` | 영어·한국어·일본어 문구 |
| `partner/developer-openapi.json` | 시범 Developer API 명세 스냅숏 |

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
docker compose config --quiet
```

Docker는 Python 3.13을 씁니다. 로컬 테스트에는 `requirements.txt`의 패키지가 필요합니다. 테스트 범위: PKCE·state·nonce 바인딩, ID 토큰 거부 사례, UserInfo·리소스 `sub` 확인, 일부·초과 권한, 설정 검증, 읽기 엔드포인트별 호출, 오락실 ID 검증, 로그아웃·만료·실패 시 토큰 폐기, worker 백오프, CSRF·Origin 확인, 등록 JSON, 언어 선택, 복구 화면, 그리고 예제가 호출하는 모든 엔드포인트가 명세에 있는지. CI는 테스트, Compose 검증, Docker 빌드를 실행합니다.

배포된 서버에서 명세 스냅숏을 갱신하려면(YAML 변환은 개발용이며 실행에는 필요 없음):

```sh
.venv/bin/pip install -r requirements-dev.txt
curl --fail --silent --show-error https://db-dev.musecat.app/developer/openapi.yaml -o /tmp/musecat-developer-openapi.yaml
.venv/bin/python scripts/update-api-schema.py /tmp/musecat-developer-openapi.yaml
.venv/bin/python -m unittest discover -s tests -v
```

현재 스냅숏은 Backend Core `main`(`2b273c9`, `docs/developer-openapi.yaml`)에서 가져왔습니다. 기준 문서는 발급자의 `/developer`와 `/developer/sign-in-with-musecat.md`입니다.

## 구현 범위

- 기밀 클라이언트 하나. 회원가입·비밀번호·이메일은 없고, 현재 로그인 외에 실제 계정 정보를 보관하지 않습니다.
- 시크릿 원문은 환경 변수에만 둡니다. 저장하는 토큰과 PKCE verifier는 암호화하고 state 조회 키는 SHA-256을 씁니다. `DATA_KEY`·`SESSION_SECRET`은 재시작해도 유지하고, 키를 데이터베이스와 함께 공개하지 마세요.
- 로그인 시도: 5분. 로컬 로그인: 10분 이하. 폐기 대기열은 최대 30일 동안 5초~5분 간격으로 재시도한 뒤 버립니다.
- 콜백 주소에 짧게 쓰이는 코드가 들어가므로 HTTP 접근 로그를 끕니다. 로그나 분석 도구에 수집하지 마세요.
- 코드 교환은 재시도하지 않으며 HTTP 429 뒤에 조회를 자동으로 반복하지 않습니다.
