"""The ZAMCOPS look shared by every email the portal sends."""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils.html import escape

SOCIETY = "Zambian Music Copyright Protection Society"


def frame(inner: str, foot: str) -> str:
    """`inner` and `foot` are HTML that is already safe. The logo's alt text is styled, so the name still shows where images are blocked."""
    site = escape(settings.PUBLIC_SITE_URL.rstrip("/"))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;background:#f2f4f3;font-family:Arial,Helvetica,sans-serif;color:#13211b">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;background:#ffffff">
<tr><td style="padding:24px 28px;border-bottom:6px solid #ff6a00"><img src="{site}/brand/zamcops-wordmark.png" alt="ZAMCOPS" width="153" height="36" style="display:block;border:0;color:#c24e00;font-size:26px;font-weight:bold"></td></tr>
<tr><td style="padding:28px;font-size:16px;line-height:1.6">{inner}</td></tr>
<tr><td style="padding:20px 28px;background:#0a4a32;color:#ffffff;font-size:13px;line-height:1.6">{SOCIETY}<br>{foot}</td></tr>
</table></td></tr></table></body></html>"""


def send_notice(to: str, subject: str, heading: str, before: str, after: str = "", code: str = "", foot: str = "", link: tuple[str, str] | None = None) -> int:
    """A short branded email to one person, with an optional one-time code set large on its own line, or a button (its words, its address)."""
    foot = foot or "You get this because this address was used on the ZAMCOPS member portal."
    big = (f'<p style="margin:0 0 20px;padding:18px 8px;background:#e3f3ea;color:#0a4a32;text-align:center;font-size:34px;line-height:1.2;'
           f'font-weight:bold;letter-spacing:8px">{escape(code)}</p>') if code else ""
    if link:
        big += (f'<p style="margin:0 0 24px"><a href="{escape(link[1])}" style="display:inline-block;padding:16px 28px;background:#0a4a32;color:#ffffff;'
                f'font-size:18px;font-weight:bold;text-decoration:none">{escape(link[0])}</a></p>')
    html = (f'<h1 style="margin:0 0 16px;font-size:24px;line-height:1.25">{escape(heading)}</h1><p style="margin:0 0 20px">{escape(before)}</p>'
            f'{big}<p style="margin:0">{escape(after)}</p>')
    text = "\n\n".join(x for x in (heading, before, code, f"{link[0]}: {link[1]}" if link else "", after, f"--\n{SOCIETY}\n{foot}") if x)
    return EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [to], reply_to=[settings.EMAIL_REPLY_TO],
                                  alternatives=[(frame(html, escape(foot)), "text/html")]).send()
