"""Small server-rendered catalog; protocol identifiers remain language-independent."""

from flask import g, request, session

LANGUAGES = {"en": "English", "ko": "한국어", "ja": "日本語"}


def m(en, ko, ja):
    return {"en": en, "ko": ko, "ja": ja}


MESSAGES = {
    "title": m(
        "Sign in with Musecat example",
        "뮤즈캣으로 로그인 예제",
        "Musecat でログイン サンプル",
    ),
    "subtitle": m(
        "A partner server that signs people in with Musecat and reads, with their consent, their profile, games, favorite arcades and visit summary. Every permission is read-only.",
        "뮤즈캣 계정으로 로그인하고, 사용자가 동의하면 프로필·게임·즐겨찾는 오락실·방문 요약을 읽는 파트너 서버 예제입니다. 모든 권한은 읽기 전용입니다.",
        "Musecat アカウントでログインし、ユーザーの同意を得てプロフィール・ゲーム・お気に入り店舗・訪問概要を読み取るパートナーサーバーの例です。権限はすべて読み取り専用です。",
    ),
    "language": m("Language", "언어", "言語"),
    "apply": m("Apply", "변경", "変更"),
    "back": m("Home", "홈", "ホーム"),
    "sign_in_title": m("Sign in with Musecat", "뮤즈캣으로 로그인", "Musecat でログイン"),
    "sign_in_hint": m(
        "Musecat shows what this app will receive and asks you to approve or decline all of it. While this app is still connected with the same permissions, it returns here without asking again. Signing out disconnects the app, so the next sign-in asks again.",
        "뮤즈캣이 이 앱이 받을 정보를 보여 주고 전체 승인 또는 거절을 묻습니다. 같은 권한으로 연결된 상태라면 다시 묻지 않고 돌아옵니다. 로그아웃하면 연결이 끊기므로 다음 로그인 때 다시 묻습니다.",
        "Musecat がこのアプリに渡す情報を表示し、すべて承認するか拒否するかを確認します。同じ権限で連携中なら再確認せずに戻ります。ログアウトすると連携が解除されるため、次のログインで再度確認します。",
    ),
    "setup_hint": m(
        "Set MUSECAT_CLIENT_SECRET (issued by the Musecat operator for MUSECAT_CLIENT_ID) and restart the sample to enable sign-in.",
        "로그인하려면 뮤즈캣 운영자가 MUSECAT_CLIENT_ID에 발급한 MUSECAT_CLIENT_SECRET을 설정하고 예제를 재시작하세요.",
        "ログインを有効にするには、Musecat 運営者が MUSECAT_CLIENT_ID に発行した MUSECAT_CLIENT_SECRET を設定し、サンプルを再起動してください。",
    ),
    "requested_scopes": m("Requested permissions", "요청하는 권한", "要求する権限"),
    "scope_openid": m(
        "An account ID unique to this app (no email or Musecat user ID)",
        "이 앱 전용 계정 ID (이메일·뮤즈캣 사용자 ID는 주지 않음)",
        "このアプリ専用のアカウント ID（メールや Musecat ユーザー ID は含まない）",
    ),
    "scope_profile": m(
        "Username, nickname, profile image, level, country and profile link",
        "아이디, 닉네임, 프로필 이미지, 레벨, 국가, 프로필 링크",
        "ユーザー名、ニックネーム、プロフィール画像、レベル、国、プロフィールリンク",
    ),
    "scope_games:read": m("Games you play", "플레이하는 게임 목록", "プレイしているゲーム"),
    "scope_favorites:read": m(
        "Favorite arcades (name, address, order)",
        "즐겨찾는 오락실 (이름·주소·순서)",
        "お気に入り店舗（名前・住所・順番）",
    ),
    "scope_visits:read": m(
        "Visit counts per arcade and last visit day (no timeline)",
        "오락실별 방문 횟수와 최근 방문일 (방문 타임라인은 제외)",
        "店舗ごとの訪問回数と最終訪問日（タイムラインは含まない）",
    ),
    "scope_arcade:read": m(
        "Public arcade details, one arcade at a time",
        "공개 오락실 상세 정보 (한 곳씩 조회)",
        "公開店舗の詳細（1 店舗ずつ）",
    ),
    "private_note": m(
        "Approved items are shared even if they are private on your Musecat profile.",
        "동의한 항목은 뮤즈캣 프로필에서 비공개로 설정했어도 이 앱에 공유됩니다.",
        "同意した項目は、Musecat プロフィールで非公開にしていてもこのアプリに共有されます。",
    ),
    "signed_in_as": m("Signed in as {name}", "{name}(으)로 로그인함", "{name} としてログイン中"),
    "musecat_user": m("Musecat user", "뮤즈캣 사용자", "Musecat ユーザー"),
    "subject": m("App-specific ID (sub)", "앱 전용 ID (sub)", "アプリ専用 ID (sub)"),
    "level": m("Level", "레벨", "レベル"),
    "country": m("Country", "국가", "国"),
    "profile_link": m("Musecat profile", "뮤즈캣 프로필", "Musecat プロフィール"),
    "profile_image": m("Profile image", "프로필 이미지", "プロフィール画像"),
    "expiry_hint": m(
        "This local login lasts at most 10 minutes and is never silently refreshed. Sign in again afterwards.",
        "이 예제의 로그인은 최대 10분이며 자동으로 연장하지 않습니다. 끝나면 다시 로그인하세요.",
        "このサンプルのログインは最長 10 分で、自動延長はしません。終了後は再ログインしてください。",
    ),
    "granted": m("Granted permissions", "받은 권한", "付与された権限"),
    "read_data": m("Read approved data", "동의받은 정보 읽기", "同意された情報を読む"),
    "read_profile": m("Profile", "프로필", "プロフィール"),
    "read_games": m("Games", "게임", "ゲーム"),
    "read_favorites": m("Favorite arcades", "즐겨찾는 오락실", "お気に入り店舗"),
    "read_visits": m("Visit summary", "방문 요약", "訪問概要"),
    "not_granted": m(
        "Not granted in this login",
        "이번 로그인에서 받지 않음",
        "今回のログインでは未付与",
    ),
    "arcade_lookup": m("Look up a public arcade", "공개 오락실 조회", "公開店舗を参照"),
    "arcade_id": m("Arcade ID", "오락실 ID", "店舗 ID"),
    "read_arcade": m("Read arcade", "오락실 정보 읽기", "店舗情報を読む"),
    "read_nearby": m("Nearby arcades", "주변 오락실", "周辺の店舗"),
    "preview_only": m("Partner preview only", "파트너 프리뷰 전용", "パートナープレビュー限定"),
    "nearby_hint": m(
        "Not part of the pilot API: only the external partner preview sandbox offers it. Uses a fixed point in Seoul (5 km); your location is never requested.",
        "시범 운영 API에는 없고 외부 파트너 프리뷰 환경에서만 제공됩니다. 서울의 고정 지점(반경 5km)으로 조회하며 위치 정보를 요청하지 않습니다.",
        "試験運用 API にはなく、外部パートナー向けプレビュー環境でのみ提供されます。ソウルの固定地点（半径 5 km）で検索し、位置情報は要求しません。",
    ),
    "nearby_unavailable": m(
        "This Musecat server does not offer nearby search (HTTP 404). Use single arcade lookup instead.",
        "이 뮤즈캣 서버는 주변 오락실 조회를 제공하지 않습니다(HTTP 404). 오락실 단건 조회를 사용하세요.",
        "この Musecat サーバーは周辺店舗検索を提供していません（HTTP 404）。店舗の個別参照を使ってください。",
    ),
    "view_arcade": m("Details", "상세", "詳細"),
    "sign_out": m("Sign out", "로그아웃", "ログアウト"),
    "sign_out_hint": m(
        "Signing out ends this app's session and revokes its Musecat tokens. It does not sign you out of Musecat.",
        "로그아웃하면 이 앱의 세션이 끝나고 뮤즈캣 토큰을 폐기합니다. 뮤즈캣에서는 로그아웃되지 않습니다.",
        "ログアウトするとこのアプリのセッションが終了し、Musecat のトークンを失効させます。Musecat からはログアウトしません。",
    ),
    "pending": m(
        "{count} token revocation(s) waiting for the worker.",
        "작업자가 처리할 토큰 폐기 요청 {count}건이 남아 있습니다.",
        "ワーカーが処理するトークン失効リクエストが {count} 件あります。",
    ),
    "registration": m("Register this app", "앱 등록", "アプリ登録"),
    "registration_hint": m(
        "During the pilot the Musecat operator registers each app. Send the registration JSON below; the operator configures it and gives you the client secret over a secure channel.",
        "시범 운영 기간에는 뮤즈캣 운영자가 앱을 등록합니다. 아래 등록 JSON을 보내면 운영자가 설정한 뒤 안전한 경로로 Client Secret을 전달합니다.",
        "試験運用期間中は Musecat 運営者がアプリを登録します。下の登録 JSON を送ると、運営者が設定して安全な方法で Client Secret を渡します。",
    ),
    "onboarding": m("Registration JSON", "등록 JSON", "登録 JSON"),
    "openapi": m("API contract (OpenAPI)", "API 명세 (OpenAPI)", "API 仕様（OpenAPI）"),
    "privacy_title": m("Privacy policy", "개인정보처리방침", "プライバシーポリシー"),
    "terms_title": m("Terms of use", "이용약관", "利用規約"),
    "no_items": m("Nothing to show.", "표시할 항목이 없습니다.", "表示する項目はありません。"),
    "raw_data": m("Raw JSON", "원본 JSON", "元の JSON"),
    "closed": m("closed", "폐업", "閉店"),
    "total_visits": m("Total visits", "총 방문", "総訪問数"),
    "distinct_arcades": m("Arcades visited", "방문한 오락실", "訪問店舗数"),
    "visit_count": m("{count} visits", "방문 {count}회", "{count} 回訪問"),
    "last_visit_day": m("last {day}", "최근 {day}", "最終 {day}"),
    "arcade_count": m("{count} arcades", "오락실 {count}곳", "{count} 店舗"),
    "countries": m("Countries", "국가", "国"),
    "arcades": m("Arcades", "오락실", "店舗"),
    "games_at_arcade": m("Games", "게임", "ゲーム"),
}

# Policy pages exist so the registration JSON can carry HTTPS policy_uri/tos_uri.
MESSAGES.update(
    {
        "privacy_body": m(
            "This sample is for development and testing. It stores only what Sign in with Musecat returns for the permissions you approve: an app-specific account ID, your profile claims, and encrypted tokens. Data read from Musecat is shown to you and not kept after the request. Your login ends after 10 minutes or when you sign out, and the sample then revokes its tokens. Queued revocations are deleted after delivery or 30 days.",
            "이 예제는 개발·테스트용입니다. 동의한 권한에 대해 ‘뮤즈캣으로 로그인’이 돌려준 정보만 저장합니다: 앱 전용 계정 ID, 프로필 정보, 암호화된 토큰. 뮤즈캣에서 읽은 데이터는 화면에 보여 주기만 하고 요청이 끝나면 보관하지 않습니다. 로그인은 10분 뒤 또는 로그아웃 시 끝나며, 그때 토큰을 폐기합니다. 폐기 대기 항목은 전달 후 또는 30일 뒤 삭제합니다.",
            "このサンプルは開発・テスト用です。同意した権限について「Musecat でログイン」が返した情報だけを保存します：アプリ専用アカウント ID、プロフィール情報、暗号化されたトークン。Musecat から読み取ったデータは表示するだけで、リクエスト後は保持しません。ログインは 10 分後またはログアウト時に終了し、その際トークンを失効させます。失効待ちの項目は送信後または 30 日後に削除します。",
        ),
        "terms_body": m(
            "This is an MIT-licensed sample provided as-is, without warranty, for testing Sign in with Musecat. Do not use it to collect real user data in production.",
            "이 예제는 ‘뮤즈캣으로 로그인’ 테스트용으로 MIT 라이선스에 따라 있는 그대로 제공되며 어떠한 보증도 하지 않습니다. 운영 환경에서 실제 사용자 정보를 수집하는 데 쓰지 마세요.",
            "このサンプルは「Musecat でログイン」のテスト用に MIT ライセンスで現状のまま提供され、いかなる保証もありません。本番環境で実際のユーザー情報の収集に使用しないでください。",
        ),
    }
)


def init_i18n(app):
    @app.before_request
    def locale():
        saved = session.get("locale")
        g.locale = (
            saved
            if saved in LANGUAGES
            else request.accept_languages.best_match(list(LANGUAGES)) or "en"
        )

    app.context_processor(
        lambda: {"t": text, "locale": g.locale, "languages": LANGUAGES}
    )


def text(key, **values):
    return MESSAGES[key][g.locale].format(**values)
