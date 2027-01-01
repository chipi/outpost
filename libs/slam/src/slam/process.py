"""A mapper that is a program of its own, behind the line (RFC-0069 section 4): it reads messages on its input and writes answers
on its output. The caller waits for each answer, so a run on a stepped clock does not depend on how busy the machine is."""

from __future__ import annotations

import queue
import subprocess
import threading

from slam.line import Answer, Ask, Home, LineError, Map, Moved, Start, View, from_line, to_line


class MapperGone(RuntimeError):
    """The program ended, said something else than the line, or gave no answer in time. The robot is then without a place."""


class ProcessMapper:
    def __init__(self, command: list[str], answer_timeout_s: float, kept=None):
        """`kept`: called with every line the mapper was given, in order: what it takes to run this map again. It must not raise and not wait."""
        self._timeout = answer_timeout_s
        self._kept = kept
        self._p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)
        self._said: queue.Queue = queue.Queue()
        self._errors: list[str] = []
        self._readers = [threading.Thread(target=self._read, daemon=True), threading.Thread(target=self._read_errors, daemon=True)]
        for t in self._readers:
            t.start()

    def _read(self):
        for text in self._p.stdout:
            self._said.put(text)
        self._said.put(None)

    def _read_errors(self):
        for text in self._p.stderr:
            self._errors = [*self._errors[-19:], text.rstrip()]

    def _why(self) -> str:
        return f": {self._errors[-1]}" if self._errors else ""

    def _send(self, m):
        try:
            line = to_line(m) + "\n"
            self._p.stdin.write(line)
            self._p.stdin.flush()
        except (OSError, ValueError) as exc:
            if isinstance(exc, LineError):
                raise
            self._readers[1].join(1.0)
            raise MapperGone(f"the mapper has ended{self._why()}") from None
        if self._kept is not None:
            self._kept(line)

    def _expect(self, kind):
        try:
            text = self._said.get(timeout=self._timeout)
        except queue.Empty:
            raise MapperGone(f"the mapper gave no answer in {self._timeout:g} s") from None
        if text is None:
            self._readers[1].join(1.0)
            raise MapperGone(f"the mapper has ended{self._why()}")
        try:
            m = from_line(text)
        except LineError as exc:
            raise MapperGone(f"the mapper said something else: {exc}") from None
        if not isinstance(m, kind):
            raise MapperGone(f"the mapper answered with {type(m).__name__}, not {kind.__name__}")
        return m

    def start(self, start: Start) -> None:
        self._send(start)

    def moved(self, moved: Moved) -> None:
        self._send(moved)

    def view(self, view: View) -> Answer:
        self._send(view)
        a = self._expect(Answer)
        if a.t_ns != view.t_ns:
            raise MapperGone(f"the mapper answered for another view: {a.t_ns}, not {view.t_ns}")
        return a

    def map(self) -> Map:
        self._send(Ask("map"))
        return self._expect(Map)

    def home(self) -> Home:
        self._send(Ask("home"))
        return self._expect(Home)

    def close(self) -> None:
        if self._p.stdin and not self._p.stdin.closed:
            try:
                self._p.stdin.close()
            except OSError:
                pass
        try:
            self._p.wait(self._timeout)
        except subprocess.TimeoutExpired:
            self._p.kill()
            self._p.wait()
        for t in self._readers:
            t.join(1.0)
        self._p.stdout.close()
        self._p.stderr.close()
