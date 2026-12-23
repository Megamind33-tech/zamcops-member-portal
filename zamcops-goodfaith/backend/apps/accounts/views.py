from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from rest_framework.authtoken.models import Token
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.zcore import audit

from . import email_codes, recovery, staff_invites
from .authentication import clear_session_cookie, issue_token, set_session_cookie
from .models import Role, User
from .serializers import (
    ChangePasswordSerializer,
    LoginSerializer,
    TwoFactorConfirmSerializer,
    TwoFactorDisableSerializer,
    TwoFactorVerifySerializer,
    UserSerializer,
)
from .throttles import LoginRateThrottle, TwoFactorVerifyRateThrottle
from .totp import (
    build_provisioning_uri,
    generate_backup_codes,
    generate_totp_secret,
    qr_code_data_uri,
    verify_totp_code,
)
from .two_factor import (
    consume_pending_2fa_token,
    create_pending_2fa_token,
    create_pending_code_token,
    drop_pending_code_token,
    hash_backup_codes,
    read_pending_code_token,
    verify_backup_code,
)


def _issue_token(user: User) -> Response:
    # Rotate auth token on every successful login so stolen tokens do not persist.
    token = issue_token(user)
    resp = Response({"token": token.key, "user": UserSerializer(user).data})
    return set_session_cookie(resp, token, user)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def login(request):
    serializer = LoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.validated_data["user"]

    if user.is_2fa_enabled:
        pending_token = create_pending_2fa_token(user.pk)
        # Do not leak profile details before the second factor succeeds.
        return Response(
            {
                "requires_2fa": True,
                "pending_token": pending_token,
            }
        )

    if email_codes.needs_code(request, user):
        try:
            to = email_codes.send("login", user, "Your ZAMCOPS sign-in code", "Is this you signing in?",
                                  "Someone with your password is signing in on a phone or computer you have not used before. If it is you, enter this code.",
                                  "If it is not you, do not share this code. Change your password: on the sign-in page, press Forgot password.")
        except email_codes.CodeError as e:
            return Response({"detail": str(e)}, status=429)
        except OSError:
            return Response({"detail": "We could not email your sign-in code just now. Try again in a few minutes."}, status=503)
        return Response({"requires_code": True, "pending_token": create_pending_code_token(user.pk), "to": to})

    return _issue_token(user)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([TwoFactorVerifyRateThrottle])
def verify_code(request):
    """The emailed code for a new phone or computer, which is then remembered."""
    pending = str(request.data.get("pending_token") or "")
    user = User.objects.filter(pk=read_pending_code_token(pending) or 0, is_active=True).first()
    if user is None:
        return Response({"detail": "That code has expired. Sign in again for a new one."}, status=400)
    try:
        email_codes.check("login", user, request.data.get("code"))
    except email_codes.CodeError as e:
        return Response({"detail": str(e)}, status=400)
    drop_pending_code_token(pending)
    return email_codes.trust_device(_issue_token(user), user)


def _resettable(email):
    """Members who have opened their account, and officers (who also need a senior officer's code: ask_senior) whose authenticator app is still asked for afterwards.
    An officer without one gets a new password from a super administrator: email alone never opens the staff console."""
    email = str(email or "").strip()
    if "@" not in email:
        return None
    u = (User.objects.filter(Q(email__iexact=email) | Q(email="", username__iexact=email), is_active=True)
         .filter(Q(role=Role.MEMBER, is_staff=False) | Q(is_staff=True, is_2fa_enabled=True)).first())
    return u if u and u.has_usable_password() else None


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def forgot_password(request):
    """Always the same answer, so nobody learns who has an account here."""
    user = _resettable(request.data.get("email"))
    if user:
        try:
            email_codes.send("reset", user, "Your ZAMCOPS password code", "Choose a new password", "Enter this code in the portal" + (". A senior officer then gets a second code, and you ask them for it." if user.is_staff else ", then choose a new password."),
                             "If you did not ask for it, ignore this email: your password has not changed.")
        except email_codes.CodeError:
            pass
        except OSError:
            return Response({"detail": "We could not send the email just now. Try again in a few minutes."}, status=503)
    return Response({"detail": "sent"})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def ask_senior(request):
    """An officer's second step: their own emailed code (or the ticket it gave, to send again) sends another code to the senior officers."""
    ticket = str(request.data.get("ticket") or "")
    try:
        if ticket:
            user = recovery.who(ticket)
            if user is None:
                return Response({"detail": "That took too long. Start again."}, status=400)
        else:
            user = _resettable(request.data.get("email"))
            if user is None or not user.is_staff:
                return Response({"detail": "That code is not right. Check the email and try again."}, status=400)
            email_codes.check("reset", user, request.data.get("code"))
            ticket = recovery.begin(user)
        titles = recovery.ask(ticket, user)
    except email_codes.CodeError as e:
        return Response({"detail": str(e)}, status=400)
    except OSError:
        return Response({"detail": "We could not email the senior officers just now. Start again in a few minutes."}, status=503)
    audit.log(None, "account.recovery_asked", user, f"{user.shown_name} asked to recover their password; codes sent to: {', '.join(titles)}", request)
    return Response({"ticket": ticket, "sent_to": titles})


def _finish_officer(request):
    ticket = str(request.data.get("ticket") or "")
    user = recovery.who(ticket)
    if user is None:
        return Response({"detail": "That took too long. Start again."}, status=400)
    password = str(request.data.get("password") or "")
    try:
        validate_password(password, user)
        helper = recovery.check(ticket, user, request.data.get("code"))
    except ValidationError as e:
        return Response({"detail": " ".join(e.messages)}, status=400)
    except email_codes.CodeError as e:
        return Response({"detail": str(e)}, status=400)
    user.set_password(password)
    user.save(update_fields=["password"])
    Token.objects.filter(user=user).delete()
    audit.log(user, "account.password_reset", user, f"Chose a new password, confirmed with the code sent to {helper.shown_name}", request, helper=helper.pk)
    recovery.finish(ticket, user, helper)
    return Response({"signed_in": False})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def reset_password(request):
    if request.data.get("ticket"):
        return _finish_officer(request)
    user = _resettable(request.data.get("email"))
    if user is None or user.is_staff:
        return Response({"detail": "That code is not right. Check the email and try again."}, status=400)
    password = str(request.data.get("password") or "")
    try:
        validate_password(password, user)
        email_codes.check("reset", user, request.data.get("code"))
    except ValidationError as e:
        return Response({"detail": " ".join(e.messages)}, status=400)
    except email_codes.CodeError as e:
        return Response({"detail": str(e)}, status=400)
    user.set_password(password)
    user.save(update_fields=["password"])
    audit.log(user, "account.password_reset", user, "Chose a new password with an emailed code", request)
    if user.is_2fa_enabled:  # the authenticator app is still asked for
        Token.objects.filter(user=user).delete()
        return Response({"signed_in": False})
    return email_codes.trust_device(_issue_token(user), user)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
@transaction.atomic
def staff_invite(request):
    """A new officer's emailed invitation: who it is for, or, with a password, their first sign-in. The console stays shut until two-factor is on."""
    user = staff_invites.find(request.data.get("invite"))
    user = user and User.objects.select_for_update().get(pk=user.pk)
    if user is None or not staff_invites.is_invited(user):  # the second look stops two people using one link at once
        return Response({"detail": "It was used already, replaced by a newer one, or is too old. If you have chosen a password, sign in with it. If not, ask a super administrator to send the invitation again."}, status=400)
    if "password" not in request.data:
        return Response({"name": user.shown_name, "email": user.email or user.username})
    password = str(request.data.get("password") or "")
    try:
        validate_password(password, user)
    except ValidationError as e:
        return Response({"detail": " ".join(e.messages)}, status=400)
    user.set_password(password)
    user.save(update_fields=["password"])
    audit.log(user, "account.invite_accepted", user, "Accepted the invitation and chose a password", request)
    return _issue_token(user)


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([TwoFactorVerifyRateThrottle])
def verify_2fa(request):
    serializer = TwoFactorVerifySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    user_id = consume_pending_2fa_token(serializer.validated_data["pending_token"])
    if user_id is None:
        return Response({"detail": "Session expired. Sign in again."}, status=400)

    try:
        user = User.objects.get(pk=user_id, is_active=True, is_2fa_enabled=True)
    except User.DoesNotExist:
        return Response({"detail": "Invalid session."}, status=400)

    code = serializer.validated_data["code"]
    if verify_totp_code(user.totp_secret, code):
        return _issue_token(user)

    ok, remaining = verify_backup_code(user.backup_codes or [], code)
    if ok:
        user.backup_codes = remaining
        user.save(update_fields=["backup_codes"])
        return _issue_token(user)

    return Response({"detail": "Invalid authenticator or backup code."}, status=400)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password(request):
    serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save()
    Token.objects.filter(user=request.user).delete()
    request.user.refresh_from_db()
    return email_codes.trust_device(clear_session_cookie(Response({"detail": "Password updated. Sign in again with your new password."})), request.user)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def logout(request):
    Token.objects.filter(user=request.user).delete()
    return clear_session_cookie(Response({"detail": "Logged out."}))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    return Response(UserSerializer(request.user).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def setup_2fa(request):
    user = request.user
    if user.is_2fa_enabled:
        return Response({"detail": "Two-factor authentication is already enabled."}, status=400)

    secret = generate_totp_secret()
    user.totp_secret = secret
    user.backup_codes = []
    user.save(update_fields=["totp_secret", "backup_codes"])

    provisioning_uri = build_provisioning_uri(secret=secret, username=user.username)
    return Response(
        {
            "secret": secret,
            "provisioning_uri": provisioning_uri,
            "qr_code": qr_code_data_uri(provisioning_uri),
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def confirm_2fa(request):
    user = request.user
    if user.is_2fa_enabled:
        return Response({"detail": "Two-factor authentication is already enabled."}, status=400)
    if not user.totp_secret:
        return Response({"detail": "Start setup before confirming."}, status=400)

    serializer = TwoFactorConfirmSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    if not verify_totp_code(user.totp_secret, serializer.validated_data["code"]):
        return Response({"detail": "Invalid code. Check your authenticator app and try again."}, status=400)

    backup_codes = generate_backup_codes()
    user.is_2fa_enabled = True
    user.backup_codes = hash_backup_codes(backup_codes)
    user.save(update_fields=["is_2fa_enabled", "backup_codes"])

    return Response(
        {
            "detail": "Two-factor authentication enabled.",
            "backup_codes": backup_codes,
            "user": UserSerializer(user).data,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def disable_2fa(request):
    user = request.user
    if not user.is_2fa_enabled:
        return Response({"detail": "Two-factor authentication is not enabled."}, status=400)

    serializer = TwoFactorDisableSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)

    user.totp_secret = ""
    user.is_2fa_enabled = False
    user.backup_codes = []
    user.save(update_fields=["totp_secret", "is_2fa_enabled", "backup_codes"])

    return Response(
        {
            "detail": "Two-factor authentication disabled.",
            "user": UserSerializer(user).data,
        }
    )
