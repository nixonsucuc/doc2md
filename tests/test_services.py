import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from doc2md.services import Answer, Service, ask
from doc2md.settings import DEFAULTS
from tests import fixtures
from tests.support import Isolated

ANSWER = {"choices": [{"message": {"content": " ## Flow\n"}}], "usage": {"total_tokens": 1500}, "model": "model-x-9"}


class Asking(Isolated):
    def setUp(self):
        super().setUp()
        self.reply, self.received = (200, ANSWER), []
        test = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.received.append((self.path, self.headers.get("Authorization"), body))
                status, reply = test.reply
                self.send_response(status)
                self.end_headers()
                self.wfile.write(reply if isinstance(reply, bytes) else json.dumps(reply).encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.service = Service.find(f"http://127.0.0.1:{server.server_port}/v1")

    def ask(self, image="diagram.png"):
        return ask(self.service, "some-model", "Describe this", self.save(image, fixtures.flowchart()))

    def test_the_answer_names_the_model_that_wrote_it(self):
        self.assertEqual(self.ask(), Answer("## Flow", 1500, "model-x-9"))
        path, authorization, body = self.received[0]
        self.assertEqual((path, authorization, body["model"]), ("/v1/chat/completions", None, "some-model"))

    def test_the_key_travels_only_in_the_header_and_never_comes_back(self):
        with mock.patch.dict("os.environ", {"DOC2MD_API_KEY": "sk-secret"}):
            self.reply = 401, {"error": {"message": "Bad key sk-secret"}}
            self.assertEqual(self.ask().problem, "Bad key your key")
        self.assertEqual(self.received[0][1], "Bearer sk-secret")
        self.assertNotIn("sk-secret", json.dumps(self.received[0][2]))

    def test_formats_services_do_not_read_are_sent_as_png(self):
        for name, mime_type in (("a.png", "image/png"), ("a.webp", "image/webp"), ("a.bmp", "image/png")):
            self.ask(name)
            url = self.received[-1][2]["messages"][0]["content"][1]["image_url"]["url"]
            self.assertTrue(url.startswith(f"data:{mime_type};base64,"))

    def test_problems_are_reduced_to_what_the_service_said(self):
        for reply, problem in (
            ((404, {"error": {"message": "Model not found."}}), "Model not found."),
            ((400, [{"error": {"message": "Bad request."}}]), "Bad request."),
            ((200, {"error": {"message": "Provider overloaded"}}), "Provider overloaded"),
            ((400, {"error": "plain words"}), "plain words"),
            ((200, {"choices": []}), "no description came back, HTTP 200"),
            ((502, b"<html>"), "unexpected answer, HTTP 502"),
            ((302, {}), "no description came back, HTTP 302"),
        ):
            self.reply = reply
            self.assertEqual(self.ask().problem, problem)

    def test_a_service_that_is_off_says_so(self):
        self.service = Service.find("http://127.0.0.1:1/v1")
        self.assertEqual(self.ask().problem, "could not reach 127.0.0.1")


class Known(Isolated):
    def test_every_known_service_is_ready_to_use(self):
        for choice in DEFAULTS["services"]:
            service = Service.find(choice)
            self.assertTrue(service.is_safe and service.needs_key and service.model and service.key_variable)

    def test_openrouter_is_told_to_avoid_providers_that_keep_data(self):
        self.assertEqual(Service.find("openrouter").options["provider"], {"data_collection": "deny"})
