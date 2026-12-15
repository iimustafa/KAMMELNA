import json
from datetime import time, timedelta
from decimal import Decimal

import anthropic
import httpx
from anthropic.types.beta import BetaMessage
from django.template import Context, Template
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from bookings.services import create_booking
from matches.services import open_match
from stadiums.tests import local, make_stadium, make_user

from . import tools
from .agent import AssistantUnavailable, ask
from .models import Conversation


def message(content, stop_reason="end_turn"):
    return BetaMessage.model_validate({
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10},
    })


class FakeClient:
    """Stands in for anthropic.Anthropic: replays scripted responses and records each request."""

    def __init__(self, *responses, error=None):
        self.responses, self.error, self.calls = list(responses), error, []
        self.beta = self
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(json.loads(json.dumps(kwargs, default=str)))
        if self.error:
            raise self.error
        return self.responses.pop(0)


class Data(TestCase):
    def setUp(self):
        self.owner = make_user("owner", User.Role.STADIUM_OWNER)
        self.player = make_user("ali", first_name="علي")
        self.player.profile.city = "الرياض"
        self.player.profile.save()
        self.stadium = make_stadium(self.owner, name="ملعب النخبة", hours=(time(16), time(23)), price_per_hour=Decimal("250"))
        day = timezone.localdate() + timedelta(days=1)
        booking = create_booking(player=self.player, stadium=self.stadium, day=day, start=local(day, 20), slot_count=1)
        self.match = open_match(booking=booking, by=self.player, title="مباراة بكرة", fee=Decimal("20"), capacity=10)


class ToolTests(Data):
    def call(self, name, **args):
        text, is_error = tools.run(self.player, name, args)
        self.assertFalse(is_error, text)
        return json.loads(text)

    def test_search_matches_returns_real_rows(self):
        result = self.call("search_matches", city="الرياض")
        self.assertEqual(result["count"], 1)
        row = result["matches"][0]
        self.assertEqual(row["url"], self.match.get_absolute_url())
        self.assertEqual(row["spots_left"], 9)
        self.assertEqual(self.call("search_matches", city="جدة")["count"], 0)

    def test_search_stadiums(self):
        result = self.call("search_stadiums", city="الرياض")
        self.assertIn("ملعب النخبة", json.dumps(result, ensure_ascii=False))

    def test_my_schedule(self):
        self.assertIn("مباراة بكرة", json.dumps(self.call("my_schedule"), ensure_ascii=False))

    def test_bad_input_is_an_error_not_a_crash(self):
        self.assertTrue(tools.run(self.player, "search_matches", {"level": "pro"})[1])
        self.assertTrue(tools.run(self.player, "search_matches", {"hack": 1})[1])
        self.assertTrue(tools.run(self.player, "drop_tables", {})[1])


class AskTests(Data):
    def test_tool_loop(self):
        client = FakeClient(
            message([{"type": "tool_use", "id": "tu_1", "name": "search_matches", "input": {"city": "الرياض"}}], "tool_use"),
            message([{"type": "text", "text": "لقيت لك [مباراة بكرة](/matches/1/) 👌"}]),
        )
        chat = Conversation.objects.create(user=self.player)
        answer = ask(chat, "فيه مباريات بكرة؟", client=client)
        self.assertIn("مباراة بكرة", answer)
        self.assertEqual(chat.turns, 1)
        first, second = client.calls
        self.assertEqual(first["model"], "claude-opus-5-5")
        self.assertEqual(first["fallbacks"], "default")
        self.assertIn("[سياق]", first["messages"][-1]["content"][0]["text"])
        self.assertIn("الرياض", first["messages"][-1]["content"][0]["text"])
        result = second["messages"][-1]["content"][0]
        self.assertEqual(result["type"], "tool_result")
        self.assertEqual(result["tool_use_id"], "tu_1")
        self.assertIn(self.match.get_absolute_url(), result["content"])
        # History replays the assistant turn unchanged, and the next question appends to it.
        self.assertEqual(len(chat.history), 4)
        client2 = FakeClient(message([{"type": "text", "text": "تمام"}]))
        ask(chat, "شكرًا", client=client2)
        self.assertEqual(client2.calls[0]["messages"][:4], json.loads(json.dumps(chat.history[:4])))

    def test_refusal(self):
        chat = Conversation.objects.create(user=self.player)
        with self.assertRaises(AssistantUnavailable):
            ask(chat, "x", client=FakeClient(message([], "refusal")))
        self.assertEqual(chat.history, [])

    def test_api_errors_become_arabic_messages(self):
        request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        error = anthropic.AuthenticationError("bad key", response=httpx.Response(401, request=request), body=None)
        chat = Conversation.objects.create(user=self.player)
        with self.assertRaisesMessage(AssistantUnavailable, "مفتاح"):
            ask(chat, "x", client=FakeClient(error=error))

    @override_settings(ASSISTANT_ENABLED=False)
    def test_disabled(self):
        with self.assertRaises(AssistantUnavailable):
            ask(Conversation.objects.create(user=self.player), "x", client=FakeClient())


class ChatPageTests(Data):
    def test_page(self):
        self.client.force_login(self.player)
        self.assertEqual(self.client.get(reverse("assistant:chat")).status_code, 200)

    def test_owner_redirected(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("assistant:chat")).status_code, 302)


class ChatFormatTests(TestCase):
    def render(self, text):
        return Template("{% load assistant_tags %}{{ text|chat_format }}").render(Context({"text": text}))

    def test_site_links_only(self):
        html = self.render("[ملعب](/stadiums/3/) و [شر](//evil.com) و [x](https://evil.com) و [y](/\\evil.com)")
        self.assertIn('<a href="/stadiums/3/">ملعب</a>', html)
        self.assertNotIn("evil.com\"", html)
        self.assertNotIn('href="//', html)
        self.assertNotIn('href="https', html)

    def test_escapes_html(self):
        html = self.render("<script>alert(1)</script> **مهم**")
        self.assertNotIn("<script>", html)
        self.assertIn("<b>مهم</b>", html)
