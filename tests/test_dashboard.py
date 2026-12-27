import csv
import http.client
import json
import re
import socket
import threading
import time
from dataclasses import replace

import cv2
import numpy as np
import pytest

from src.car.fake_car import decode_packet
from src.car.link import CarLink, load_link_config
from src.core.road import Road, SpeedPlan
from src.recorder.run_recorder import Telemetry
from src.web import hebrew
from src.web.board import Board
from src.web.drivers import HeldButtons, build_driver
from src.web.laps import LapClock
from src.web.permit import DrivePermit, SafeLink
from src.web.runs import find_run_file, list_runs
from src.web.server import DashboardServer, lan_addresses
from src.web.session import CarSession, Refused, Rig, open_rig
from src.web.video import Snapshot, VideoFeed, draw
from src.web.window import Seen, describe
from tests.conftest import ROOT
from tools import dashboard
from tools.car import CHECK_STEPS, make_fake

PAGE = "page-1"


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def wait_until(condition, seconds=10.0):
    end = time.monotonic() + seconds
    while not (value := condition()):
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.005)
    return value


# Permission to drive

def test_permit_ends_without_heartbeat_and_a_late_one_does_not_revive_it():
    clock = Clock()
    permit = DrivePermit(clock)
    assert not permit.number()
    permit.grant(PAGE)
    clock.now += 0.9
    permit.beat(PAGE)
    clock.now += 0.9
    assert permit.number()
    permit.beat("another page")
    clock.now += 0.2
    permit.beat(PAGE)
    assert not permit.number()
    assert permit.reason == "no_contact"


def test_every_go_gets_a_new_number():
    permit = DrivePermit(Clock())
    first = permit.grant(PAGE)
    permit.revoke("stop")
    assert permit.grant(PAGE) != first


@pytest.fixture
def receiver():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(1.0)
        yield sock


def test_link_refuses_speed_without_permit_and_never_exceeds_the_slider(receiver):
    config = replace(load_link_config(ROOT / "configs/real.yaml"), ip="127.0.0.1",
                     port=receiver.getsockname()[1])
    permit = DrivePermit()
    with CarLink(config) as car_link:
        link = SafeLink(car_link, permit, 20)
        link.send(70, 30)
        assert link.last == (70, 0)
        permit.grant(PAGE)
        link.send(70, 30)
        assert link.last == (70, 20)
        permit.revoke("stop")
        link.send(70, 30)  # a decision that was already on its way when STOP was pressed
        assert link.last == (70, 0)


def test_stop_gets_through_while_the_check_tool_is_silent(receiver):
    config = replace(load_link_config(ROOT / "configs/real.yaml"), ip="127.0.0.1",
                     port=receiver.getsockname()[1])
    permit = DrivePermit()
    with CarLink(config) as car_link:
        link = SafeLink(car_link, permit, 30)
        permit.grant(PAGE)
        link.go_silent(True)
        while True:  # empty what was sent before the silence
            try:
                receiver.settimeout(0.1)
                receiver.recv(64)
            except TimeoutError:
                break
        permit.revoke("stop")
        link.stop()
        assert decode_packet(config, receiver.recv(64)) == (50, 0)
        link.go_silent(True)  # the tool has not noticed the stop yet
        receiver.recv(64)
        assert receiver.recv(64)


def test_held_buttons_let_go_by_themselves():
    clock = Clock()
    held = HeldButtons(clock)
    held.press(100, True)
    assert held.current() == (100, True)
    clock.now += 0.6
    assert held.current() == (50, False)


# Laps

def test_laps_are_counted_from_go_not_from_the_start_line():
    clock = Clock()
    laps = LapClock(lap_cm=100, clock=clock)
    laps.start(progress_cm=70)
    clock.now += 4
    laps.update(169)
    assert laps.laps_s == []
    clock.now += 1
    laps.update(171)
    assert laps.laps_s == [5]
    clock.now += 3
    laps.stop()
    clock.now += 50
    assert laps.seconds() == 8


def test_only_the_button_counts_laps_of_the_real_car():
    clock = Clock()
    laps = LapClock(lap_cm=None, clock=clock)
    laps.start(None)
    clock.now += 6
    laps.update(None)
    assert laps.laps_s == []
    laps.mark()
    clock.now += 7
    laps.mark()
    assert laps.laps_s == [6, 7]


# Saved runs

@pytest.fixture
def runs(tmp_path):
    folder = tmp_path / "runs" / "20260101-120000-000"
    folder.mkdir(parents=True)
    (folder / "commands.csv").write_text("time,frame,wheel,speed\n0.000,0,50,0\n2.500,1,50,30\n")
    (folder / "raw.mp4").write_bytes(b"x" * 2000)
    (folder / "sim.yaml").write_text("secret")
    (tmp_path / "secret.csv").write_text("secret")
    return tmp_path / "runs"


def test_runs_are_listed_with_their_length(runs):
    (runs / "replay").mkdir()  # made by another tool: no commands.csv
    [run] = list_runs(runs)
    assert run["name"] == "20260101-120000-000"
    assert run["seconds"] == 2.5
    assert set(run["files"]) == {"commands.csv", "raw.mp4"}


@pytest.mark.parametrize(("name", "file"), [
    ("..", "secret.csv"), ("20260101-120000-000", "../../secret.csv"),
    ("20260101-120000-000", "sim.yaml"), ("20260101-120000-000/..", "commands.csv"),
    ("", "commands.csv"), ("C:", "raw.mp4"), ("20260101-120000-000", "..\\..\\secret.csv")])
def test_only_run_files_can_be_downloaded(runs, name, file):
    assert find_run_file(runs, name, file) is None


def test_a_run_file_is_found(runs):
    assert find_run_file(runs, "20260101-120000-000", "raw.mp4").read_bytes() == b"x" * 2000


# Hebrew

def test_every_question_and_fix_of_the_tools_is_in_hebrew():
    texts = [step.question for step in CHECK_STEPS]
    texts += [fix for step in CHECK_STEPS for fix in step.fixes.values()]
    for text in texts:
        assert re.search("[א-ת]", hebrew.translate(text)), text


def test_answers_become_buttons():
    assert [b["answer"] for b in hebrew.buttons("Did it turn? [y/n] ")] == ["y", "n"]
    assert [b["answer"] for b in hebrew.buttons(CHECK_STEPS[3].question)] == ["f", "b", "n"]
    assert [b["answer"] for b in hebrew.buttons("then press Enter. ")] == [""]


# Video for the page

def test_feed_encodes_only_what_is_watched_and_survives_a_bad_road():
    feed = VideoFeed()
    frame = np.full((720, 1280, 3), 90, np.uint8)
    try:
        feed.publish(Snapshot(frame, frame, view=None, road=Road(mask=np.zeros((2, 2), bool),
                                                                center=np.ones((3, 2)))))
        number, jpeg = feed.next_jpeg("overlay", 0, 3.0)
        assert jpeg[:2] == b"\xff\xd8" and len(jpeg) < 100_000
        assert feed.next_jpeg("overlay", number, 0.05) is None
        feed.publish(None)
        assert not feed.live
    finally:
        feed.close()


# The whole program with the simulated car, in real time

class Desk:
    """A running dashboard, its simulated car, and every command that reached the car."""

    def __init__(self, tmp_path, make_driver=build_driver):
        self.commands = []  # (time, wheel, speed)
        self.broken = threading.Event()  # set: the camera sends nothing

        self.runs = tmp_path / "runs"
        self.session = CarSession(runs_root=self.runs, open_rig=self._open,
                                  make_driver=make_driver)
        self.server = DashboardServer(self.session, "127.0.0.1", 0, token="good-token")
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.seq = 0

    def _open(self, source, track):
        self.track = track
        config, fake = make_fake(load_link_config(ROOT / "configs/real.yaml"))
        self.fake = fake
        receive, read = fake._receive, fake.read

        def spy():
            new = receive()
            self.commands += [(time.monotonic(), *command) for command in new]
            return new

        def read_or_hang():
            while self.broken.is_set():
                for command in fake._receive():
                    fake.sim.send(*command)
                time.sleep(0.02)
            return read()

        fake._receive, fake.read = spy, read_or_hang
        return Rig(config, fake.sim.config, lambda: fake,
                   lambda: fake.sim.ground_truth().progress_cm, 100.0, Board(fake.sim).draw)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body, headers or {})
            answer = connection.getresponse()
            return answer.status, answer.read()
        finally:
            connection.close()

    def post(self, action, page=PAGE, **data):
        self.seq += 1
        body = json.dumps({"page": page, "seq": self.seq, **data})
        status, answer = self.request("POST", f"/api/{action}?token=good-token", body, {
            "Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"})
        return status, json.loads(answer)

    def state(self):
        return self.session.state(PAGE)

    def connect(self, mode="lane", limit=30):
        assert self.post("choose", mode=mode, limit=limit)[0] == 200
        assert self.post("connect", source="sim")[0] == 200
        wait_until(lambda: self.state()["phase"] == "ready")

    def speed(self):
        return self.commands[-1][2] if self.commands else 0.0

    def saved(self):
        """The drives of this test. The page also lists the races of the project."""
        return [run for run in self.session.runs() if (self.runs / run["name"]).exists()]

    def close(self):
        self.broken.clear()
        self.session.close()
        self.server.shutdown()
        self.server.server_close()


class Heart:
    """Plays the page: a heartbeat every 0.1 s, and the held buttons if there are any."""

    def __init__(self, desk, hold=None):
        self.desk, self.hold, self.silent = desk, hold, threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self.silent.wait(0.1):
            self.desk.session.beat(PAGE, True)
            if self.hold:
                self.desk.post("hold", **self.hold)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.silent.set()
        self.thread.join()


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    desk = Desk(tmp_path)
    yield desk
    desk.close()


def test_requests_without_token_or_from_elsewhere_are_rejected(desk):
    own = f"http://127.0.0.1:{desk.port}"
    good = {"Content-Type": "application/json", "Origin": own}
    body = json.dumps({"page": PAGE, "seq": 1, "source": "sim"})
    for path in ("/", "/?token=bad", "/video?view=raw", "/runs", "/runs/a/raw.mp4?token=x"):
        assert desk.request("GET", path)[0] == 403
    assert desk.request("GET", "/?token=good-token", headers={"Host": "evil.com"})[0] == 403
    for path, headers in (
            ("/api/connect", good), ("/api/connect?token=bad", good),
            ("/api/connect?token=good-token", {**good, "Origin": "http://evil.com"}),
            ("/api/connect?token=good-token", {"Content-Type": "application/json"}),
            ("/api/connect?token=good-token", {**good, "Host": f"evil.com:{desk.port}",
                                               "Origin": f"http://evil.com:{desk.port}"})):
        assert desk.request("POST", path, body, headers)[0] == 403, (path, headers)
    assert desk.request("POST", "/api/connect?token=good-token", body,
                        {**good, "Content-Type": "text/plain"})[0] == 415
    assert desk.request("POST", "/api/connect?token=good-token", "[1", good)[0] == 400
    assert desk.request("POST", "/api/connect?token=good-token", "[1]", good)[0] == 400
    assert desk.request("POST", "/api/close?token=good-token", body, good)[0] == 404
    assert desk.state()["phase"] == "idle"


def test_page_is_served_and_needs_nothing_from_the_internet(desk):
    status, page = desk.request("GET", "/?token=good-token")
    text = page.decode("utf-8")
    assert status == 200 and 'dir="rtl"' in text
    assert not re.search(r"(src|href)=[\"']?(https?:)?//|@import", text)
    outside = re.findall(r"url\((?!#).{8}", text)  # url(#...) is a drawing inside the page itself
    assert outside == ['url("${link(']  # only letters from this program


def test_the_page_fits_a_phone_held_upright_or_sideways(desk):
    page = desk.request("GET", "/?token=good-token")[1].decode()
    assert "width=device-width, initial-scale=1, viewport-fit=cover" in page
    assert "(orientation: landscape)" in page  # sideways the bars get thin, or they hide the camera
    assert "-webkit-text-size-adjust: 100%" in page  # an iPhone enlarges the letters when it turns
    for side in ("left", "right", "bottom"):  # nothing under the front camera or the line at the bottom
        assert f"env(safe-area-inset-{side})" in page


def test_a_phone_opens_the_page_by_scanning_a_code(desk, monkeypatch):
    monkeypatch.setattr("src.web.server.lan_addresses", lambda: ["127.0.0.1", "10.0.0.7"])
    phones, code = "/phones?token=good-token", "/code?token=good-token&name="
    assert json.loads(desk.request("GET", phones)[1]) == []  # without --phone no phone can come in
    assert desk.request("GET", code + "127.0.0.1")[0] == 404
    desk.server.phones = True
    assert json.loads(desk.request("GET", phones)[1]) == ["127.0.0.1", "10.0.0.7"]
    status, png = desk.request("GET", code + "127.0.0.1")
    picture = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_GRAYSCALE)
    site, address = f"http://127.0.0.1:{desk.port}", cv2.QRCodeDetector().detectAndDecode(picture)[0]
    assert status == 200 and address == site + "/?token=good-token"
    assert desk.request("GET", address.removeprefix(site))[0] == 200
    assert desk.request("GET", code + "evil.com")[0] == 404


def test_the_page_starts_at_the_speed_that_its_note_recommends(desk):
    page = desk.request("GET", "/?token=good-token")[1].decode()
    recommended = int(re.search(r"התחילו ב-(\d+)%", page)[1])
    assert desk.state()["limit"] == recommended == 40  # the speed of our recorded races


def test_the_page_gets_its_letters_and_the_boards_from_this_program(desk):
    page = desk.request("GET", "/?token=good-token")[1].decode()
    for part in ("hebrew", "latin"):
        font = desk.request("GET", f"/font?token=good-token&name=rubik-{part}")
        assert font[0] == 200 and font[1][:4] == b"wOF2"
    assert "name=rubik-${part}`" in page
    for name in re.findall(r'data-track="(\w+)"', page):
        status, jpeg = desk.request("GET", f"/track?token=good-token&name={name}")
        height, width = jpeg_size(jpeg)
        assert status == 200 and width > height > 400
    for path in ("/font?name=OFL", "/font?name=../page", "/track?name=../configs/sim", "/track?"):
        assert desk.request("GET", path + "&token=good-token")[0] == 404


def test_downloads_stay_inside_the_runs_folder(desk, tmp_path):
    (tmp_path / "secret.csv").write_text("secret")
    (desk.runs / "a-run").mkdir(parents=True)
    (desk.runs / "a-run" / "commands.csv").write_text("time\n")
    assert desk.request("GET", "/runs/a-run/commands.csv?token=good-token") == (200, b"time\n")
    for path in ("/runs/../secret.csv", "/runs/a-run/../../secret.csv",
                 "/runs/%2e%2e/secret.csv", "/runs/a-run/..%2f..%2fsecret.csv",
                 "/runs/a-run/..%5c..%5csecret.csv", "//etc/passwd"):
        status, answer = desk.request("GET", path + "?token=good-token")
        assert status == 404 and b"secret" not in answer


def test_go_drives_the_camera_driver_then_stop_works_with_a_stalled_viewer(desk):
    desk.connect()
    assert desk.post("connect", source="sim")[1]["error"] == "busy"
    stalled = socket.create_connection(("127.0.0.1", desk.port))
    stalled.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
    stalled.sendall(f"GET /video?view=overlay&token=good-token HTTP/1.1\r\n"
                    f"Host: 127.0.0.1:{desk.port}\r\n\r\n".encode())
    assert desk.speed() == 0
    with Heart(desk):
        assert desk.post("go")[0] == 200
        wait_until(lambda: desk.fake.sim.ground_truth().progress_cm > 15)
        assert desk.state()["phase"] == "driving"
        assert desk.post("go", page="page-2")[1]["error"] == "driving"
        assert desk.post("choose", mode="manual", limit=30)[1]["error"] == "driving"
        gaps = np.diff([c[0] for c in desk.commands[-60:]])
        assert gaps.max() < 0.2  # the viewer that reads nothing does not slow the loop
        pressed_s = time.monotonic()
        assert desk.post("stop")[0] == 200
        assert time.monotonic() - pressed_s < 0.15
        wait_until(lambda: desk.commands[-1][0] > pressed_s + 0.4)
    after = [c for c in desk.commands if c[0] > pressed_s + 0.15]
    assert len(after) > 5 and not any(c[2] for c in after)
    stalled.close()
    state = desk.state()
    assert (state["phase"], state["reason"]) == ("ready", "stop")
    wait_until(lambda: desk.fake.sim.ground_truth().speed_cm_s < 1)
    assert desk.fake.lane_exits == 0


def test_the_run_is_saved_from_go_to_stop(desk):
    desk.connect()
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.fake.sim.ground_truth().progress_cm > 5)
        desk.post("stop")
    [run] = wait_until(lambda: desk.saved())
    with open(desk.runs / run["name"] / "commands.csv") as file:
        speeds = [int(row["speed"]) for row in csv.DictReader(file)]
    assert len(speeds) > 5 and all(speeds[:-1])  # STOP may already be in the last one


def test_silent_page_stops_the_car_and_a_late_heartbeat_does_not_start_it(desk):
    desk.connect()
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.speed() > 0)
    silent_s = time.monotonic()
    wait_until(lambda: desk.speed() == 0, 1.5)
    assert 0.7 < time.monotonic() - silent_s < 1.4
    with Heart(desk):
        time.sleep(0.3)
        assert desk.speed() == 0
    assert desk.state()["reason"] == "no_contact"


def test_go_is_needed_after_the_video_was_lost(desk):
    desk.connect()
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.speed() > 0)
        desk.broken.set()
        wait_until(lambda: desk.speed() == 0, 1.5)  # video_timeout_s is 1.0
        wait_until(lambda: not desk.state()["video"], 1.0)
        assert desk.post("go")[1]["error"] == "no_video"
        desk.broken.clear()
        wait_until(lambda: desk.state()["video"])
        time.sleep(0.3)
        assert desk.speed() == 0 and desk.state()["reason"] == "video_lost"
        assert desk.post("go")[0] == 200
        wait_until(lambda: desk.speed() > 0)


def test_manual_drives_only_while_held(desk):
    desk.connect(mode="manual", limit=20)
    with Heart(desk) as heart:
        desk.post("hold", wheel=100, gas=True)
        time.sleep(0.15)
        assert desk.speed() == 0  # GO first
        desk.post("go")
        time.sleep(0.15)
        assert desk.speed() == 0  # the button must be pressed after GO
        heart.hold = {"wheel": 100, "gas": True}
        wait_until(lambda: desk.speed() > 0)
        assert desk.commands[-1][1:] == pytest.approx((100, 20), abs=3)
        assert desk.post("hold", page="page-2", wheel=0, gas=True)[0] == 409
        heart.hold = None
        released_s = time.monotonic()
        desk.post("hold", wheel=50, gas=False)
        wait_until(lambda: desk.commands[-1][0] > released_s + 0.4)
        assert not any(c[2] for c in desk.commands if c[0] > released_s + 0.15)
        # A press that got stuck on the way and arrives after the release changes nothing.
        body = {"page": PAGE, "seq": 1, "wheel": 50, "gas": True}
        with pytest.raises(Refused, match="late"):
            desk.session.hold(**body)
        # A finger that is lost without a message (phone froze) lets go too.
        desk.post("hold", wheel=50, gas=True)
        wait_until(lambda: desk.speed() > 0)
        wait_until(lambda: desk.speed() == 0, 0.9)
        assert desk.state()["phase"] == "driving"


def test_disconnect_stops_and_connecting_again_does_not_drive(desk):
    desk.connect()
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.speed() > 0)
        desk.post("disconnect")
        wait_until(lambda: desk.state()["phase"] == "idle")
        assert desk.speed() == 0
        desk.commands.clear()
        desk.connect()
        time.sleep(0.3)
        assert desk.commands and not any(c[2] for c in desk.commands)


def test_a_crash_of_the_driver_stops_the_car_and_is_reported(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    calls = []

    def fragile(*args):
        driver = build_driver(*args)
        decide = driver.decide

        def crash_later(time_s, frame):
            calls.append(1)
            if desk.speed() > 0:
                raise RuntimeError("boom")
            return decide(time_s, frame)

        driver.decide = crash_later
        return driver

    desk = Desk(tmp_path, fragile)
    try:
        desk.connect()
        with Heart(desk):
            desk.post("go")
            wait_until(lambda: desk.state()["phase"] == "idle")
        assert desk.state()["error"] == "crash" and "boom" in desk.state()["detail"]
        assert not desk.session.permit.number()
    finally:
        desk.close()


def test_race_driver_shows_its_road_and_plan(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)

    def race_stub(mode, sim, limit, held):
        assert mode == "race"
        driver = build_driver("lane", sim, limit, held)
        rows, columns = 310, 480
        driver.road = Road(np.ones((rows, columns), bool),
                           np.array([[10.0, 0], [20, 0], [30, 2]]), confidence=0.8)
        driver.plan = SpeedPlan(driver.road.center, np.array([10.0, 20, 15]),
                                np.array([0.0, 0.8, 1.4]), 25.0, "accelerate")
        return driver

    desk = Desk(tmp_path, race_stub)
    try:
        desk.connect(mode="race")
        state = wait_until(lambda: (s := desk.state())["plan"] and s)
        assert state["plan"] == {"action": "accelerate", "time_s": [0.0, 0.8, 1.4],
                                 "speed_cm_s": [10.0, 20.0, 15.0], "target_pct": 25.0}
        assert state["road"] == {"visible": True, "confidence": 0.8}
        for view in ("raw", "overlay", "road"):
            assert desk.session.feed.next_jpeg(view, 0, 3.0)
    finally:
        desk.close()


def test_the_real_race_driver_has_what_the_page_shows(monkeypatch):
    pytest.importorskip("src.control.race_driver")
    monkeypatch.chdir(ROOT)
    config, fake = make_fake(load_link_config(ROOT / "configs/real.yaml"))
    driver = build_driver("race", fake.sim.config, 20, HeldButtons())
    frame = fake.read()[1]
    wheel, speed = driver.decide(0.0, frame)
    fake.release()
    seen = Seen(frame, wheel, speed, Telemetry())
    status = json.loads(json.dumps(describe(driver, seen)))
    assert 0 < speed <= 20
    assert set(status["road"]) == {"visible", "confidence"}
    assert len(status["plan"]["time_s"]) > 5 and max(status["plan"]["speed_cm_s"]) > 0
    road = replace(driver.road, center=np.array([[10.0, 0], [20, 0], [30, 0]]))
    snapshot = Snapshot(frame, frame, driver.view(frame), road)
    assert (draw(snapshot, "overlay") == frame).all()  # already drawn by the driving loop
    assert (draw(snapshot, "road") == (0, 255, 255)).all(axis=2).any()  # yellow middle


def answer_all(desk, answers):
    texts = []
    for answer in answers:
        question = wait_until(lambda: desk.state()["question"])
        texts.append(question["text"])
        assert desk.post("answer", id=question["id"], answer=answer)[0] == 200
        wait_until(lambda: (desk.state()["question"] or {}).get("id") != question["id"])
    return texts


def test_check_tool_asks_on_the_page_and_reports(desk, monkeypatch):
    monkeypatch.setattr("tools.car.hold", lambda link, wheel, speed, _: link.send(wheel, speed))
    desk.connect()
    with Heart(desk):
        assert desk.post("tool", name="check")[0] == 200
        texts = answer_all(desk, ["", "y", "y", "y", "n"])
        assert all(re.search("[א-ת]", text) for text in texts)
        wait_until(lambda: desk.state()["phase"] == "ready")
    result = desk.state()["result"]
    assert result["tool"] == "check" and len(result["lines"]) == 2
    assert "הטע" in result["lines"][0]


def test_motor_tool_suggests_a_value_and_changes_no_file(desk, monkeypatch):
    before = (ROOT / "configs/real.yaml").read_bytes()
    monkeypatch.setattr("tools.car.hold", lambda link, wheel, speed, _: link.send(wheel, speed))
    desk.connect()
    with Heart(desk):
        desk.post("tool", name="motor")
        answer_all(desk, ["", "n", "n", "f"])
        wait_until(lambda: desk.state()["phase"] == "ready")
    assert "motor_start_byte: 152" in desk.state()["result"]["lines"][0]
    assert (ROOT / "configs/real.yaml").read_bytes() == before


def test_stop_ends_a_tool(desk):
    desk.connect()
    with Heart(desk):
        desk.post("tool", name="latency")
        wait_until(lambda: desk.speed() > 0)
        pressed_s = time.monotonic()
        desk.post("stop")
        wait_until(lambda: desk.state()["phase"] == "ready", 3.0)
    assert not any(c[2] for c in desk.commands if c[0] > pressed_s + 0.15)
    assert desk.state()["reason"] == "stop"


def jpeg_size(jpeg):
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR).shape[:2]


def test_the_page_shows_the_whole_simulated_board(desk):
    assert desk.request("GET", "/video?view=board&token=good-token")[0] == 404
    assert desk.post("connect", source="sim", track="white_1")[0] == 200
    wait_until(lambda: desk.state()["phase"] == "ready")
    assert desk.track == "white_1" and desk.state()["track"] == "white_1"
    assert desk.state()["board"]
    number, still = desk.session.feed.next_jpeg("board", 0, 3.0)
    assert jpeg_size(still) != jpeg_size(desk.session.feed.next_jpeg("overlay", 0, 3.0)[1])
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.fake.sim.ground_truth().progress_cm > 5)
        assert desk.session.feed.next_jpeg("board", number, 3.0)[1] != still
    desk.post("disconnect")
    wait_until(lambda: desk.state()["phase"] == "idle")
    assert not desk.state()["board"]


def test_a_real_car_has_no_board(desk):
    desk.connect()
    desk.session.feed.board = None  # as with the real car: nobody knows where it is
    assert not desk.state()["board"]
    assert desk.request("GET", "/video?view=board&token=good-token")[0] == 404


def test_saved_drives_can_be_watched_but_not_while_driving(desk):
    desk.connect()
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.fake.sim.ground_truth().progress_cm > 5)
        desk.post("stop")
    [run] = wait_until(lambda: desk.saved())
    link = f"/picture?token=good-token&run={run['name']}&file=overlay.mp4&at="
    status, jpeg = desk.request("GET", link + "0.2")
    assert status == 200 and jpeg_size(jpeg) == (360, 640)
    for bad in ("nan", "-1", "soon", ""):
        assert desk.request("GET", link + bad)[0] == 400
    assert desk.request("GET", link.replace("overlay.mp4", "commands.csv") + "0")[0] == 404
    assert desk.request("GET", link.replace(run["name"], "..") + "0")[0] == 404
    assert desk.request("GET", link.replace("good", "bad") + "0")[0] == 403
    with Heart(desk):
        desk.post("go")
        wait_until(lambda: desk.speed() > 0)
        status, answer = desk.request("GET", link + "0.2")
        assert (status, json.loads(answer)["error"]) == (409, "driving")


def test_the_races_of_the_project_are_in_the_list(desk):
    races = {run["name"]: run for run in json.loads(desk.request("GET", "/runs?token=good-token")[1])}
    assert "real-car-1" in races
    original = "raw-floor-only.mp4"
    assert races["real-car-5"]["files"][original] > 0
    assert desk.request("GET", f"/runs/real-car-5/{original}?token=good-token")[0] == 200
    link = "/picture?token=good-token&run=real-car-1&file=overlay-floor-only.mp4&at=20"
    assert desk.request("GET", link)[0] == 200


def test_bad_values_are_refused(desk):
    for change in ({"mode": "fly", "limit": 20}, {"mode": "lane", "limit": 101},
                   {"mode": "lane", "limit": 0}, {"mode": "lane", "limit": "fast"},
                   {"mode": "lane", "limit": float("nan")}):
        assert desk.post("choose", **change)[0] == 400
    assert desk.post("go")[1]["error"] == "not_ready"
    assert desk.post("connect", source="plane")[0] == 400
    for track in ("../configs/sim", "", 3, None):
        assert desk.post("connect", source="sim", track=track)[0] == 400


def test_practice_mode_never_opens_the_real_car(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    session = CarSession(runs_root=tmp_path, only_sim=True)
    with pytest.raises(Refused, match="only_sim"):
        session.connect("car")
    session.close()


def test_real_rig_uses_the_real_address(monkeypatch):
    monkeypatch.chdir(ROOT)
    rig = open_rig("car")
    assert rig.config.ip == "172.16.11.1" and rig.lap_cm is None and rig.progress_cm is None


def test_addresses_are_only_those_that_a_phone_can_reach(monkeypatch):
    here = ("127.0.0.1", "192.168.56.1", "10.0.0.7")  # the second is a network inside VirtualBox
    monkeypatch.setattr("socket.getaddrinfo", lambda *_: [(0, 0, 0, "", (a, 0)) for a in here])
    addresses = lan_addresses()
    assert "10.0.0.7" in addresses
    assert not any(a.startswith(("127.", "192.168.56.")) for a in addresses)


def test_an_address_from_an_earlier_start_explains_what_to_do(desk):
    status, body = desk.request("GET", "/?token=an-old-token")
    page = body.decode()
    assert status == 403 and "<html" in page and "This computer" in page
    assert "good-token" not in page
    assert json.loads(desk.request("GET", "/runs?token=an-old-token")[1]) == {"error": "forbidden"}


def test_the_page_opens_by_itself(monkeypatch, capsys):
    """Nobody has to copy an address from the terminal, where Ctrl+C would close the site."""
    opened, pages = threading.Event(), []
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr("sys.argv", ["dashboard", "--fake", "--port", "0"])
    monkeypatch.setattr("webbrowser.open", lambda page: (pages.append(page), opened.set()))
    monkeypatch.setattr(DashboardServer, "serve_forever", lambda self: opened.wait(5))
    dashboard.main()
    printed = capsys.readouterr().out
    assert len(pages) == 1 and pages[0].startswith("http://127.0.0.1:") and pages[0] in printed
    assert "Ctrl+C" in printed
