"""Safe, localized recovery advice; upstream descriptions are never displayed."""

import json

from flask import g, jsonify, make_response, render_template, request

from .common import ProtocolError

# OAuth error codes are bounded here rather than copying untrusted upstream text.
UPSTREAM_CODES = {
    "invalid_request": 400,
    "invalid_client": 401,
    "invalid_grant": 400,
    "invalid_scope": 400,
    "unsupported_grant_type": 400,
    "unauthorized_client": 403,
    "access_denied": 403,
    "invalid_token": 401,
    "insufficient_scope": 403,
    "not_found": 404,
    "temporarily_unavailable": 503,
}


def upstream_error(response):
    """Read a small error envelope, preserving only recognized codes and delays."""
    if response.code == 429:
        delay = response.headers.get("Retry-After", "")
        delay = (
            int(delay)
            if delay.isascii() and delay.isdigit() and len(delay) <= 4
            else None
        )
        return ProtocolError(
            "rate_limited", 429, retry_after=delay if delay and delay <= 3600 else None
        )
    if response.code >= 500:
        return ProtocolError("musecat_unavailable", 503)
    try:
        raw = response.read(8193)
        data = json.loads(raw) if len(raw) <= 8192 else None
        code = data.get("error") if isinstance(data, dict) else None
        if isinstance(code, str) and code in UPSTREAM_CODES:
            return ProtocolError(code, UPSTREAM_CODES[code])
    except (ValueError, UnicodeError, OSError):
        pass
    if response.code in (404, 405):
        # An endpoint this server does not offer (for example a preview-only API).
        return ProtocolError("not_found", 404)
    return ProtocolError("musecat_request_failed", 502)


# Each entry supplies a cause and a deliberate next step. Never replay a callback
# or retry a code exchange automatically: authorization codes are single-use.
ADVICE = {
    "origin": {
        "en": (
            "The browser origin does not match this sample's configured HTTPS address.",
            "Open the sample at PARTNER_ORIGIN and sign in again. After changing a tunnel URL, update the server configuration and registered URLs, then restart the sample.",
        ),
        "ko": (
            "브라우저 주소가 예제에 설정한 HTTPS 주소와 일치하지 않습니다.",
            "PARTNER_ORIGIN 주소에서 다시 로그인하세요. 터널 주소가 바뀌었다면 서버 설정과 등록 주소를 함께 수정한 뒤 예제를 재시작하세요.",
        ),
        "ja": (
            "ブラウザーの接続元が設定された HTTPS アドレスと一致しません。",
            "PARTNER_ORIGIN のアドレスでログインし直してください。トンネル URL を変更した場合はサーバー設定と登録 URL を更新し、サンプルを再起動してください。",
        ),
    },
    "client": {
        "en": (
            "The app's client ID, secret or registration is missing or does not match Musecat.",
            "Check MUSECAT_CLIENT_ID and MUSECAT_CLIENT_SECRET against the registration the Musecat operator configured, and that MUSECAT_SCOPES only asks for registered scopes. Keep the secret on the server; restart and sign in again after correcting it.",
        ),
        "ko": (
            "앱의 Client ID·시크릿 또는 등록 정보가 없거나 뮤즈캣 설정과 맞지 않습니다.",
            "MUSECAT_CLIENT_ID·MUSECAT_CLIENT_SECRET이 뮤즈캣 운영자가 등록한 값과 같은지, MUSECAT_SCOPES가 등록된 권한만 요청하는지 확인하세요. 시크릿은 서버에만 두고, 수정한 뒤 재시작하고 다시 로그인하세요.",
        ),
        "ja": (
            "アプリの Client ID・シークレット・登録情報がないか、Musecat の設定と一致しません。",
            "MUSECAT_CLIENT_ID・MUSECAT_CLIENT_SECRET が Musecat 運営者の登録と同じか、MUSECAT_SCOPES が登録済みの権限だけを要求しているか確認してください。シークレットはサーバーだけに保存し、修正後に再起動して再ログインしてください。",
        ),
    },
    "callback": {
        "en": (
            "The callback address does not match the registered redirect URI.",
            "Compare PARTNER_ORIGIN + /oidc/callback, character for character, with the registered redirect URI. Correct the configuration and start a new login; do not reopen an old callback.",
        ),
        "ko": (
            "콜백 주소가 등록한 리다이렉트 URI와 일치하지 않습니다.",
            "PARTNER_ORIGIN + /oidc/callback이 등록한 리다이렉트 URI와 글자 하나까지 같은지 비교하세요. 설정을 수정한 뒤 로그인을 새로 시작하고 이전 콜백 주소를 다시 열지 마세요.",
        ),
        "ja": (
            "コールバックが登録済みのリダイレクト URI と一致しません。",
            "PARTNER_ORIGIN + /oidc/callback が登録済みのリダイレクト URI と一字一句同じか確認してください。設定修正後に新しいログインを開始し、古いコールバックは開き直さないでください。",
        ),
    },
    "verification": {
        "en": (
            "The login response could not be verified, so no new login was accepted.",
            "Return home and start a fresh login in the same browser. Keep cookies enabled and use the configured HTTPS address. If it repeats, check issuer, callback, server time and signing-key configuration.",
        ),
        "ko": (
            "로그인 응답 검증에 실패하여 새 로그인을 허용하지 않았습니다.",
            "홈으로 돌아가 같은 브라우저에서 로그인을 새로 시작하세요. 쿠키를 허용하고 설정한 HTTPS 주소를 사용하세요. 반복되면 발급자·콜백·서버 시각·서명 키 설정을 확인하세요.",
        ),
        "ja": (
            "ログイン応答を検証できなかったため、新しいログインを受け付けませんでした。",
            "ホームに戻り、同じブラウザーでログインを最初から開始してください。Cookie を有効にし、設定済み HTTPS アドレスを使用してください。繰り返す場合は発行者・コールバック・サーバー時刻・署名鍵設定を確認してください。",
        ),
    },
    "expired": {
        "en": (
            "The authorization code expired, was already used, or is no longer valid.",
            "Return home and sign in again. Do not refresh the callback page or reuse its URL.",
        ),
        "ko": (
            "인증 코드가 만료되었거나 이미 사용되었거나 유효하지 않습니다.",
            "홈으로 돌아가 다시 로그인하세요. 콜백 페이지를 새로고침하거나 주소를 재사용하지 마세요.",
        ),
        "ja": (
            "認証コードが期限切れ、使用済み、または無効です。",
            "ホームに戻ってログインし直してください。コールバックの再読み込みや URL の再利用は避けてください。",
        ),
    },
    "denied": {
        "en": (
            "Consent was declined, so this app received nothing.",
            "You can stay signed out. To try again, return home, sign in with Musecat and review the requested information before continuing.",
        ),
        "ko": (
            "동의를 거절해서 이 앱은 아무 정보도 받지 않았습니다.",
            "로그인하지 않은 채로 두어도 됩니다. 다시 시도하려면 홈에서 뮤즈캣으로 로그인하고 요청하는 정보를 확인한 뒤 계속하세요.",
        ),
        "ja": (
            "同意が拒否されたため、このアプリは何も受け取っていません。",
            "ログインしないままでも構いません。再試行する場合はホームから Musecat でログインし、要求される情報を確認してから続行してください。",
        ),
    },
    "scope": {
        "en": (
            "This login was not granted the permission that this read needs.",
            "Check that the app's registration and MUSECAT_SCOPES include the scope, then sign out and sign in again. Musecat asks for consent again when new permissions are requested.",
        ),
        "ko": (
            "이번 로그인에서 이 조회에 필요한 권한을 받지 않았습니다.",
            "앱 등록과 MUSECAT_SCOPES에 해당 권한이 있는지 확인한 뒤 로그아웃하고 다시 로그인하세요. 새 권한을 요청하면 뮤즈캣이 다시 동의를 받습니다.",
        ),
        "ja": (
            "今回のログインでは、この参照に必要な権限を受け取っていません。",
            "アプリの登録と MUSECAT_SCOPES にその権限があるか確認し、ログアウトして再ログインしてください。新しい権限を要求すると Musecat が再度同意を求めます。",
        ),
    },
    "notfound": {
        "en": (
            "Musecat has no public item with that ID.",
            "Check the arcade ID. Private arcades are never returned, even to a signed-in app.",
        ),
        "ko": (
            "해당 ID의 공개 항목이 뮤즈캣에 없습니다.",
            "오락실 ID를 확인하세요. 비공개 오락실은 로그인한 앱에도 반환되지 않습니다.",
        ),
        "ja": (
            "その ID の公開項目は Musecat にありません。",
            "店舗 ID を確認してください。非公開の店舗はログイン済みのアプリにも返されません。",
        ),
    },
    "rate": {
        "en": (
            "Too many requests were sent. No automatic retry was performed.",
            "Wait for the indicated delay, or at least one minute if none is given, then retry the action once. If this happened during login or code exchange, start a new login rather than replaying the callback.",
        ),
        "ko": (
            "요청 횟수 제한에 도달했습니다. 자동으로 재시도하지 않았습니다.",
            "표시된 시간만큼, 안내가 없다면 최소 1분 기다린 뒤 한 번 다시 시도하세요. 로그인이나 코드 교환 중 발생했다면 콜백을 재사용하지 말고 로그인을 새로 시작하세요.",
        ),
        "ja": (
            "リクエスト回数の上限に達しました。自動再試行は行っていません。",
            "表示された時間、表示がなければ少なくとも 1 分待ってから一度だけ再試行してください。ログインやコード交換中の場合はコールバックを再利用せず、新しいログインを開始してください。",
        ),
    },
    "reconnect": {
        "en": (
            "Your Musecat login expired or was revoked, so this app signed you out.",
            "Sign in with Musecat again. If you already approved the same permissions, Musecat skips the consent screen.",
        ),
        "ko": (
            "뮤즈캣 로그인이 만료되었거나 연결이 해제되어 이 앱에서 로그아웃했습니다.",
            "뮤즈캣으로 다시 로그인하세요. 같은 권한에 이미 동의했다면 동의 화면 없이 바로 돌아옵니다.",
        ),
        "ja": (
            "Musecat のログインが期限切れか連携が解除されたため、このアプリからログアウトしました。",
            "Musecat で再ログインしてください。同じ権限に同意済みなら同意画面は表示されません。",
        ),
    },
    "unavailable": {
        "en": (
            "Musecat could not be reached or returned an invalid response.",
            "Check service availability and the configured issuer. Retry ordinary reads later. If login was interrupted, start a new login after the service recovers; do not replay a code exchange.",
        ),
        "ko": (
            "뮤즈캣에 접속할 수 없거나 유효하지 않은 응답을 받았습니다.",
            "서비스 상태와 발급자 주소 설정을 확인하세요. 일반 조회는 나중에 다시 시도하세요. 로그인이 중단되었다면 복구 후 새로 시작하고 코드 교환을 재사용하지 마세요.",
        ),
        "ja": (
            "Musecat に接続できないか、無効な応答を受信しました。",
            "サービスの稼働状況と発行者アドレス設定を確認してください。通常の参照は後で再試行してください。ログインが中断された場合は復旧後に新しく開始し、コード交換を再実行しないでください。",
        ),
    },
    "login": {
        "en": (
            "You are not signed in to this sample, or your 10-minute login has ended.",
            "Return home and choose Sign in with Musecat. Never enter your Musecat password into this example.",
        ),
        "ko": (
            "이 예제에 로그인하지 않았거나 10분 로그인 시간이 끝났습니다.",
            "홈에서 ‘뮤즈캣으로 로그인’을 누르세요. 이 예제에 뮤즈캣 비밀번호를 입력하지 마세요.",
        ),
        "ja": (
            "このサンプルにログインしていないか、10 分間のログインが終了しました。",
            "ホームで「Musecat でログイン」を選んでください。このサンプルに Musecat のパスワードを入力しないでください。",
        ),
    },
    "generic": {
        "en": (
            "The request could not be completed.",
            "Return home, check the app configuration and sign in again rather than reusing a callback. If it persists, look up the error code below in the sample's README.",
        ),
        "ko": (
            "요청을 완료하지 못했습니다.",
            "홈에서 앱 설정을 확인하고 콜백을 재사용하지 말고 다시 로그인하세요. 반복되면 아래 오류 코드를 예제 README에서 찾아보세요.",
        ),
        "ja": (
            "リクエストを完了できませんでした。",
            "ホームでアプリ設定を確認し、コールバックを再利用せずにログインし直してください。続く場合は下のエラーコードをサンプルの README で確認してください。",
        ),
    },
}

GROUPS = {
    "origin": {"invalid_origin"},
    "client": {
        "invalid_client",
        "unauthorized_client",
        "invalid_scope",
        "oidc_configuration_required",
    },
    "callback": {"redirect_uri_mismatch", "invalid_redirect_uri"},
    "verification": {
        "invalid_state",
        "invalid_nonce",
        "invalid_id_token",
        "invalid_csrf",
        "invalid_musecat_identity",
        "invalid_musecat_token",
        "invalid_oidc_metadata",
    },
    "expired": {"invalid_grant"},
    "denied": {"access_denied"},
    "scope": {"scope_not_granted", "insufficient_scope"},
    "notfound": {"not_found"},
    "rate": {"rate_limited"},
    "reconnect": {"invalid_token"},
    "unavailable": {
        "musecat_unavailable",
        "temporarily_unavailable",
        "musecat_request_failed",
        "invalid_musecat_response",
        "musecat_response_too_large",
    },
    "login": {"login_required"},
}

LABELS = {
    "en": (
        "Action needed",
        "Cause",
        "Next step",
        "Return home",
        "Error code",
        "Retry after (seconds)",
    ),
    "ko": (
        "확인이 필요합니다",
        "원인",
        "다음 단계",
        "홈으로 돌아가기",
        "오류 코드",
        "재시도 대기 시간 (초)",
    ),
    "ja": (
        "確認が必要です",
        "原因",
        "次の手順",
        "ホームに戻る",
        "エラーコード",
        "再試行までの待機時間（秒）",
    ),
}


def error_response(exc):
    # Protocol endpoints stay machine-readable even when an incorrect client
    # sends Accept: text/html. HTML is opt-in for interactive browser routes.
    protocol = request.path in {
        "/onboarding.json",
        "/developer-openapi.json",
        "/health",
    }
    wants_html = (
        not protocol
        and request.args.get("format") != "json"
        and request.accept_mimetypes["text/html"]
        > request.accept_mimetypes["application/json"]
    )
    if wants_html:
        locale = getattr(g, "locale", "en")
        group = next(
            (key for key, codes in GROUPS.items() if exc.code in codes), "generic"
        )
        response = make_response(
            render_template(
                "error.html",
                title=LABELS[locale][0],
                labels=LABELS[locale],
                advice=ADVICE[group][locale],
                error_code=exc.code,
                retry_after=exc.retry_after,
            ),
            exc.status,
        )
    else:
        response = make_response(jsonify(error=exc.code), exc.status)
    if exc.retry_after:
        response.headers["Retry-After"] = str(exc.retry_after)
    response.vary.add("Accept")
    response.vary.add("Accept-Language")
    return response
