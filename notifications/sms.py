"""Text messages to Saudi mobiles. The provider is chosen in settings (SMS_BACKEND):

- console  : print the message in the server terminal (default, nothing is sent)
- locmem   : keep messages in ``outbox`` (tests)
- unifonic : Unifonic REST API — needs SMS_UNIFONIC_APP_SID and SMS_SENDER
- taqnyat  : Taqnyat API — needs SMS_TAQNYAT_TOKEN and SMS_SENDER

Nothing is sent while NOTIFY_BY_SMS is off. Sending never raises: a failed SMS must not break a booking.
"""
import json
import logging
import sys
import urllib.parse
import urllib.request

from django.conf import settings

log = logging.getLogger(__name__)
outbox = []


def _digits(phone):
    return phone.lstrip("+")


def _post(url, data, headers):
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 — fixed provider URLs
        return response.status


def _unifonic(phone, text):
    data = urllib.parse.urlencode({
        "AppSid": settings.SMS_UNIFONIC_APP_SID,
        "SenderID": settings.SMS_SENDER,
        "Recipient": _digits(phone),
        "Body": text,
    }).encode()
    return _post("https://el.cloud.unifonic.com/rest/SMS/messages", data, {"Content-Type": "application/x-www-form-urlencoded"})


def _taqnyat(phone, text):
    data = json.dumps({"recipients": [_digits(phone)], "body": text, "sender": settings.SMS_SENDER}).encode()
    return _post("https://api.taqnyat.sa/v1/messages", data, {
        "Content-Type": "application/json", "Authorization": f"Bearer {settings.SMS_TAQNYAT_TOKEN}",
    })


def send_sms(phone, text):
    if not phone or not settings.NOTIFY_BY_SMS:
        return False
    backend = settings.SMS_BACKEND
    try:
        if backend == "locmem":
            outbox.append({"to": phone, "body": text})
        elif backend == "unifonic":
            _unifonic(phone, text)
        elif backend == "taqnyat":
            _taqnyat(phone, text)
        else:
            sys.stdout.write(f"\n----- SMS to {phone} -----\n{text}\n---------------------------\n")
        return True
    except Exception:  # network, provider or config error
        log.exception("SMS to %s failed", phone)
        return False
