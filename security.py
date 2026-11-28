import hmac

from flask import abort, request, session


def validate_csrf():
    expected = session.get("csrf_token", "")
    provided = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected.encode(), provided.encode()):
        abort(400, description="Invalid or missing form security token.")
