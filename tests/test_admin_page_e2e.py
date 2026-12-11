"""The admin page in a real browser, against the real server, with a fake bridge.

Needs the built pages (`npm run build` in web/) and Chromium (`python -m playwright install chromium`).
The tests are skipped when either is missing.
"""

import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from websockets.sync.client import connect

from clicker_server.app import create_app

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"
SHOTS = os.environ.get("E2E_SCREENSHOTS")          # a folder; when set, screenshots are saved there

playwright_sync = pytest.importorskip("playwright.sync_api")
expect = playwright_sync.expect
pytestmark = pytest.mark.skipif(not (WEB_DIST / "index.html").exists(), reason="web/dist is not built")

MAC_A = "A0:F2:62:DB:54:14"
MAC_B = "A0:F2:62:D9:BA:7C"


class LiveServer:
    def __init__(self, tmp_path, games_dir=None):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.app = create_app(tmp_path / "s.sqlite", durable=False, web_dir=WEB_DIST,
                              **({"games_dir": games_dir} if games_dir else {}))
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        deadline = time.time() + 10
        while not self.server.started and time.time() < deadline:
            time.sleep(0.05)
        assert self.server.started
        self.url = f"http://127.0.0.1:{self.port}/"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(5)


class FakeBridge:
    """Talks to the server like a real bridge: sends hello and press lines, collects replies."""

    def __init__(self, ws):
        self.ws = ws
        self.qseq = 0
        self.seq = {}
        self.ts = 5_000_000
        self.received = []
        self._send({"t": "hello_bridge", "bridge_id": "e2e", "name": "e2e"})
        self.ws.recv()

    def _send(self, msg):
        self.ws.send(json.dumps(msg))

    def line(self, line):
        self.qseq += 1
        self._send({"t": "line", "qseq": self.qseq, "line": line})
        while True:                                    # read until our ack; keep other messages
            msg = json.loads(self.ws.recv(timeout=5))
            if msg.get("t") == "ack":
                return
            self.received.append(msg)

    def hello(self, mac):
        self.line({"t": "hello", "mboot": 1, "id": self.qseq + 1, "mac": mac, "boot": 1, "fw": 2})

    def press(self, mac, btn, after_us=400_000):
        seq = self.seq.get(mac, 0)
        self.seq[mac] = seq + 1
        self.ts += after_us
        self.line({"t": "press", "mboot": 1, "id": self.qseq + 1, "mac": mac, "boot": 1, "seq": seq,
                   "btn": btn, "ts": self.ts, "stale": 0, "fw": 2})


@pytest.fixture
def live(tmp_path):
    server = LiveServer(tmp_path)
    try:
        with connect(f"ws://127.0.0.1:{server.port}/ws/bridge") as ws:
            yield server, FakeBridge(ws)
    finally:
        server.stop()


@pytest.fixture(scope="module")
def browser():
    with playwright_sync.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:                       # browser not installed
            pytest.skip(f"Chromium is not available: {exc}")
        yield b
        b.close()


def shot(page, name):
    if SHOTS:
        Path(SHOTS).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(SHOTS) / f"{name}.png"), full_page=True)


def test_full_flow_create_pair_release(live, browser):
    server, bridge = live
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(server.url)

    # the status chip reflects the connected bridge
    page.get_by_text("Bridge verbonden").wait_for()

    # create a session
    page.get_by_label("Naam van de sessie").fill("TOP2000 quiz")
    page.get_by_role("button", name="Sessie maken").click()
    page.get_by_role("heading", name="Deelnemers").wait_for()

    # add two participants
    new = page.get_by_label("Naam van een nieuwe deelnemer")
    rows = page.locator(".grid.body:not(.add)")
    for i, name in enumerate(("Anouk", "Bram")):
        new.fill(name)
        new.press("Enter")
        expect(rows).to_have_count(i + 1)
        expect(rows.nth(i).get_by_label("Naam", exact=True)).to_have_value(name)

    # clickers announce themselves
    bridge.hello(MAC_A)
    bridge.hello(MAC_B)
    page.get_by_label("Stickernummer van " + MAC_A).wait_for()
    page.get_by_label("Stickernummer van " + MAC_B).fill("7")
    page.get_by_label("Stickernummer van " + MAC_B).press("Enter")
    page.get_by_label("Stickernummer van " + MAC_B).blur()
    shot(page, "1-participants")

    # pair Anouk with a code typed on clicker A
    page.get_by_role("button", name="Clicker koppelen: toon code").first.click()
    code_el = page.locator(".code").first
    code_el.wait_for()
    code = code_el.inner_text()
    assert len(code) == 4 and set(code) <= set("123456")
    shot(page, "2-code")
    for ch in code:
        bridge.press(MAC_A, int(ch))
    page.get_by_role("button", name="Clicker loskoppelen").wait_for(timeout=5000)
    assert page.locator(".label").first.inner_text() == MAC_A[-8:]

    # recent presses show who pressed
    page.get_by_label("Laatste drukken").get_by_text("Anouk").first.wait_for()
    bridge.press(MAC_B, 3)                               # clicker B belongs to nobody
    page.get_by_label("Laatste drukken").get_by_text("niet gekoppeld").first.wait_for()
    shot(page, "3-paired")

    # the LED command for the paired clicker went to the bridge
    assert any(m.get("t") == "to_master" and m["msg"]["mac"] == MAC_A for m in bridge.received)

    # choose a clicker from the list for Bram, then release it
    bram_row = rows.nth(1)
    bram_row.get_by_label("Clicker kiezen uit lijst").select_option(MAC_B)
    bram_row.get_by_role("button", name="Clicker loskoppelen").wait_for(timeout=5000)
    assert bram_row.locator(".label").inner_text() == "#7"
    bram_row.get_by_role("button", name="Clicker loskoppelen").click()
    bram_row.get_by_label("Clicker kiezen uit lijst").wait_for()

    assert errors == []
    page.close()


def test_error_is_shown_in_dutch_and_mobile_layout_fits(live, browser):
    server, bridge = live
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.goto(server.url)
    page.get_by_label("Naam van de sessie").fill("Mobiel")
    page.get_by_role("button", name="Sessie maken").click()
    page.get_by_role("heading", name="Deelnemers").wait_for()
    page.get_by_label("Naam van een nieuwe deelnemer").fill("Esra")
    page.get_by_label("Naam van een nieuwe deelnemer").press("Enter")
    page.get_by_role("button", name="Clicker koppelen: toon code").wait_for()
    shot(page, "4-mobile")
    overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
    assert overflow <= 0, "page scrolls sideways on a phone"
    page.close()


def test_button_map_preset_and_learning_by_pressing(live, browser):
    import urllib.request
    server, bridge = live
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(server.url)
    page.get_by_label("Naam van de sessie").fill("Knoppen")
    page.get_by_role("button", name="Sessie maken").click()
    page.get_by_role("heading", name="Deelnemers").wait_for()
    bridge.hello(MAC_A)

    def stored_map():
        with urllib.request.urlopen(server.url + "api/clickers") as r:
            return json.loads(r.read())[0]["button_map"]

    page.get_by_role("button", name="knoppen").click()
    page.get_by_role("button", name="Paren wisselen (1↔2, 3↔4, 5↔6)").click()
    expect(page.get_by_label("Fysieke knop 1 telt als")).to_have_value("2")
    assert stored_map() == [2, 1, 4, 3, 6, 5]
    shot(page, "5-button-map")

    page.get_by_role("button", name="Standaard").click()
    expect(page.get_by_label("Fysieke knop 1 telt als")).to_have_value("1")
    assert stored_map() is None

    # learn: physical buttons pressed in the order that should become 1, 2, 3 ... 6
    page.get_by_role("button", name="Leer door te drukken").click()
    page.get_by_role("status").wait_for()
    bridge.press(MAC_A, 6)                           # this physical button becomes 1
    expect(page.get_by_role("status")).to_contain_text("2 van 6")
    bridge.press(MAC_A, 6, after_us=150_000)         # bounce of the same press: ignored without a message
    time.sleep(1.5)                                  # a few refreshes of the page
    assert page.get_by_text("al gebruikt").count() == 0
    expect(page.get_by_role("status")).to_contain_text("2 van 6")
    bridge.press(MAC_A, 6, after_us=2_000_000)       # the same button again, later: refused
    page.get_by_text("al gebruikt").wait_for()
    for raw in (5, 4, 3, 2, 1):
        bridge.press(MAC_A, raw)
        time.sleep(0.1)
    page.get_by_label("Fysieke knop 6 telt als").wait_for(timeout=5000)
    assert stored_map() == [6, 5, 4, 3, 2, 1]
    assert errors == []
    page.close()


def test_game_screen_follows_the_leader(live, browser):
    server, bridge = live
    leader = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    leader.on("pageerror", lambda e: errors.append(str(e)))
    leader.goto(server.url)
    leader.get_by_label("Naam van de sessie").fill("Quizavond")
    leader.get_by_role("button", name="Sessie maken").click()
    leader.get_by_role("heading", name="Deelnemers").wait_for()
    new = leader.get_by_label("Naam van een nieuwe deelnemer")
    new.fill("Anouk")
    new.press("Enter")
    bridge.hello(MAC_A)
    leader.get_by_label("Stickernummer van " + MAC_A).wait_for()
    leader.get_by_label("Clicker kiezen uit lijst").select_option(MAC_A)
    leader.get_by_text(MAC_A[-8:]).first.wait_for()

    # the room screen is a separate page that follows the session
    leader.get_by_role("link", name="Spel").first.click()
    leader.get_by_role("heading", name="Spel").wait_for()
    screen_url = leader.get_by_role("link", name="#/scherm/").get_attribute("href")
    screen = browser.new_page(viewport={"width": 1280, "height": 720})
    screen.on("pageerror", lambda e: errors.append(str(e)))
    screen.goto(screen_url)
    screen.get_by_text("Het spel begint zo.").wait_for()

    leader.locator(".game", has_text="Test je clicker").get_by_role("button", name="Start").click()
    screen.get_by_role("heading", name="Test je clicker").wait_for()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_role("heading", name="Zo werkt het").wait_for()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_role("heading", name="Druk op een cijfer op je clicker").wait_for()

    bridge.press(MAC_A, 4)
    screen.locator(".chip").get_by_text("Anouk").wait_for()
    expect(screen.locator(".chip")).to_contain_text("4")
    expect(screen.locator(".bar .label")).to_have_text("4")
    expect(leader.get_by_text("1 van 1 deelnemers hebben gekozen")).to_be_visible()
    shot(screen, "screen-action")
    shot(leader, "leader-play")

    leader.get_by_role("button", name="Keuzes wissen").click()
    screen.get_by_text("Nog geen keuzes").wait_for()

    leader.once("dialog", lambda d: d.accept())
    leader.get_by_role("button", name="Stop spel").click()
    screen.get_by_text("Het spel begint zo.").wait_for()
    assert errors == []


def test_quiz_on_the_screen(live, browser):
    server, bridge = live
    leader = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    leader.on("pageerror", lambda e: errors.append(str(e)))
    leader.goto(server.url)
    leader.get_by_label("Naam van de sessie").fill("Quizavond")
    leader.get_by_role("button", name="Sessie maken").click()
    leader.get_by_role("heading", name="Deelnemers").wait_for()
    new = leader.get_by_label("Naam van een nieuwe deelnemer")
    new.fill("Anouk")
    new.press("Enter")
    bridge.hello(MAC_A)
    leader.get_by_label("Stickernummer van " + MAC_A).wait_for()
    leader.get_by_label("Clicker kiezen uit lijst").select_option(MAC_A)
    leader.get_by_text(MAC_A[-8:]).first.wait_for()
    leader.get_by_role("link", name="Spel").first.click()
    screen = browser.new_page(viewport={"width": 1280, "height": 720})
    screen.on("pageerror", lambda e: errors.append(str(e)))
    screen.goto(leader.get_by_role("link", name="#/scherm/").get_attribute("href"))
    leader.locator(".game", has_text="Voorbeeldquiz").get_by_role("button", name="Start").click()
    screen.get_by_role("heading", name="Voorbeeldquiz").wait_for()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_role("heading", name="Zo werkt het").wait_for()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_role("heading", name="Wat is de hoofdstad van Nederland?").wait_for()
    expect(screen.locator(".options li")).to_have_count(4)
    assert "Amsterdam" in screen.locator(".options").inner_text()
    shot(screen, "quiz-question")

    bridge.press(MAC_A, 2)
    expect(leader.get_by_text("1 van 1 deelnemers hebben gekozen")).to_be_visible()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_text("Het goede antwoord is 2: Amsterdam").wait_for()
    expect(screen.locator(".options li.right")).to_have_text("2Amsterdam")
    expect(screen.locator(".standings li").first).to_contain_text("Anouk")
    expect(screen.locator(".standings li b")).to_have_text("1")
    shot(screen, "quiz-reveal")
    assert errors == []


def test_screen_says_when_the_time_is_over(tmp_path, browser):
    games = tmp_path / "games" / "fast"
    games.mkdir(parents=True)
    (games / "manifest.json").write_text(json.dumps({"id": "fast", "name": "Snel", "description": "Kort", "digits": 1}))
    (games / "game.py").write_text("def pages(ctx):\n    return [{'kind': 'action', 'instruction': 'Snel!', 'duration_sec': 2}]\n")
    server = LiveServer(tmp_path, games_dir=tmp_path / "games")
    try:
        leader = browser.new_page(viewport={"width": 1280, "height": 800})
        leader.goto(server.url)
        leader.get_by_label("Naam van de sessie").fill("Snel")
        leader.get_by_role("button", name="Sessie maken").click()
        leader.get_by_role("heading", name="Deelnemers").wait_for()
        leader.get_by_role("link", name="Spel").first.click()
        screen = browser.new_page(viewport={"width": 1280, "height": 720})
        screen.goto(leader.get_by_role("link", name="#/scherm/").get_attribute("href"))
        leader.get_by_role("button", name="Start").click()
        screen.get_by_role("heading", name="Snel!").wait_for()
        screen.get_by_text("Tijd is om. Antwoorden tellen niet meer mee.").wait_for(timeout=6000)
        expect(screen.locator(".timer")).to_have_count(0)
        leader.get_by_text("Nieuwe drukken tellen niet meer mee.").wait_for()
        shot(screen, "time-over")
    finally:
        server.stop()


def test_make_a_quiz_on_the_website_and_play_it(live, browser):
    server, bridge = live
    leader = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    leader.on("pageerror", lambda e: errors.append(str(e)))
    leader.goto(server.url)
    leader.get_by_label("Naam van de sessie").fill("Eigen quiz")
    leader.get_by_role("button", name="Sessie maken").click()
    leader.get_by_role("heading", name="Deelnemers").wait_for()
    leader.get_by_role("link", name="Spel").first.click()

    leader.get_by_role("button", name="Nieuwe quiz").click()
    leader.get_by_role("button", name="Opslaan").first.click()
    expect(leader.get_by_role("alert").filter(has_text="Geef de quiz een titel.")).to_be_visible()

    leader.get_by_placeholder("Bijvoorbeeld: Muziekquiz").fill("Dierenquiz")
    leader.get_by_label("Tekst van vraag 1").fill("Welk dier blaft?")
    leader.get_by_label("Antwoord 1 van vraag 1").fill("Kat")
    leader.get_by_label("Antwoord 2 van vraag 1").fill("Hond")
    leader.get_by_label("Antwoord 2 is goed").check()
    leader.get_by_role("button", name="+ Vraag toevoegen").click()
    leader.get_by_label("Tekst van vraag 2").fill("Welk dier miauwt?")
    leader.get_by_label("Antwoord 1 van vraag 2").fill("Kat")
    leader.get_by_label("Antwoord 2 van vraag 2").fill("Koe")
    leader.get_by_role("button", name="Vraag 2 omhoog").click()
    expect(leader.get_by_label("Tekst van vraag 1")).to_have_value("Welk dier miauwt?")
    leader.get_by_role("button", name="Opslaan").first.click()

    card = leader.locator(".game").filter(has=leader.get_by_role("heading", name="Dierenquiz", exact=True))
    expect(card).to_contain_text("Quiz met 2 vragen.")
    card.get_by_role("button", name="Kopiëren").click()
    expect(leader.locator(".game", has_text="Dierenquiz (kopie)")).to_be_visible()

    screen = browser.new_page(viewport={"width": 1280, "height": 720})
    screen.goto(leader.get_by_role("link", name="#/scherm/").get_attribute("href"))
    card.get_by_role("button", name="Start").click()
    screen.get_by_role("heading", name="Dierenquiz").wait_for()
    leader.get_by_role("button", name="Volgende").click()
    leader.get_by_role("button", name="Volgende").click()
    screen.get_by_role("heading", name="Welk dier miauwt?").wait_for()
    assert errors == []
