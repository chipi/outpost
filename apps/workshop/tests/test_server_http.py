"""The Workshop's HTTP framing: a refusal that is sent before the request's body is read must not leave that body on a kept-alive connection to
be parsed as the next request."""
import re
import socket
import unittest

from test_app import Base

SMUGGLED = "GET /api/v1/sensors HTTP/1.1\r\nHost: {host}\r\n\r\n"


class RefusalsDoNotDesynchronise(Base):
    def exchange(self, method, path, headers):
        """Send one request whose body is a second, complete request; return every response status the server sends before it closes or goes quiet."""
        host = f"127.0.0.1:{self.server.port}"
        body = SMUGGLED.format(host=host)
        head = {"Host": host, "Content-Type": "application/json", "Content-Length": str(len(body)), **headers}
        raw = f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in head.items()) + "\r\n" + body
        with socket.create_connection(("127.0.0.1", self.server.port), timeout=2) as s:
            s.sendall(raw.encode())
            data = b""
            try:
                while chunk := s.recv(65536):
                    data += chunk
            except socket.timeout:
                pass
        return re.findall(r"HTTP/1\.1 (\d{3})", data.decode(errors="replace"))

    def test_a_bad_host_a_post_outside_the_api_a_bad_origin_and_a_put_each_get_one_answer_and_a_closed_connection(self):
        cases = {
            "bad host": ("POST", "/api/v1/units", {"Host": "evil.example"}, "403"),
            "post outside the api": ("POST", "/web/unit.js", {}, "405"),
            "bad origin": ("POST", "/api/v1/units", {"Origin": "http://evil.example"}, "403"),
            "put": ("PUT", "/api/v1/units", {}, "405"),
        }
        for name, (method, path, headers, status) in cases.items():
            answers = self.exchange(method, path, headers)
            self.assertEqual(len(answers), 1, f"{name}: the body was taken for a second request: {answers}")
            self.assertEqual(answers, [status], name)


if __name__ == "__main__":
    unittest.main()
