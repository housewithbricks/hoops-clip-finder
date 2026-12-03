"""Smoke test on a synthetic clip: a green 'shirt' runs right, holds an orange 'ball' overhead
at t=1.5-2.0 s, then shoots it up in an arc at t=2.0-3.4 s.

Run: python3 -m unittest discover -s tests
"""
import json, os, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from hoopsclip import find  # noqa: E402
from hoopsclip.video import PRESETS, cut, ffprobe  # noqa: E402

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

# shirt: 60x80 at y=500, x = 100 + 40t. ball: 14x14, held just above the shirt, then a parabola.
BALL_X = "130+40*t-7"
BALL_Y = "if(lt(t,2),466,466-600*(t-2)+400*(t-2)*(t-2))"
GRAPH = (
    "color=c=0x404048:s=540x960:r=30:d=5[bg];"
    "color=c=0x22c55e:s=60x80:r=30:d=5[shirt];"
    "color=c=0xff7a1a:s=14x14:r=30:d=5[ball];"
    "[bg][shirt]overlay=x='100+40*t':y=500[a];"
    f"[a][ball]overlay=x='{BALL_X}':y='{BALL_Y}':enable='between(t,1.5,3.4)'"
)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="hoops-test-")
        cls.src = os.path.join(cls.tmp, "game.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-filter_complex", GRAPH,
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", "5", cls.src], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_probe(self):
        i = ffprobe(self.src)
        self.assertEqual(i["upright"], (540, 960))
        self.assertFalse(i["hdr"])
        self.assertAlmostEqual(i["duration"], 5.0, delta=0.1)

    def test_find_mine_and_any(self):
        d = find.scan(self.src, PRESETS["green"], fps=10, width=270)
        json.dumps(d)  # must be serialisable
        mine = find.candidates(d, min_area=10, top=5)
        self.assertTrue(mine, "no 'mine' candidates")
        self.assertTrue(any(1.3 <= c["start"] <= 2.2 for c in mine), mine)
        air = find.shots_in_air(d, top=5)
        self.assertTrue(air, "no 'any' candidates")
        self.assertTrue(any(1.9 <= c["start"] <= 3.0 for c in air), air)

    def test_pick_color(self):
        (h, s, v), rng = find.pick_color(self.src, 1.0, 160, 540)
        self.assertTrue(40 <= h <= 85, (h, s, v))
        self.assertTrue(rng[0][0][0] <= h <= rng[0][1][0])

    def test_sheet_and_cut(self):
        out = os.path.join(self.tmp, "s.jpg")
        self.assertEqual(find.sheet(self.src, out, 1.0, dur=2, fps=2, cols=4, crop=(0, 300, 540, 400), grid=True), 4)
        self.assertTrue(os.path.getsize(out) > 0)
        clip = os.path.join(self.tmp, "c.mp4")
        cut(self.src, clip, 1.0, 2.0, width=540)
        i = ffprobe(clip)
        self.assertEqual(i["upright"], (540, 960))
        self.assertAlmostEqual(i["duration"], 2.0, delta=0.15)

    def test_profile_and_verify(self):
        from hoopsclip.cli import main
        prof = os.path.join(self.tmp, "me.profile.json")
        main(["profile", self.src, prof, "--t", "1.0", "--x", "160", "--y", "540", "--features", "test"])
        with open(prof) as fh:
            p = json.load(fh)
        self.assertTrue(os.path.exists(p["ref_image"]))
        self.assertTrue(40 <= p["median_hsv"][0] <= 85)
        out = os.path.join(self.tmp, "verify")
        main(["verify", self.src, out, "--t", "2.0", "--x", "200", "--y", "540", "--follow", "2"])
        self.assertEqual(sorted(os.listdir(out)), ["1-context.jpg", "2-release.jpg", "3-follow.jpg"])

    def test_session_loop(self):
        """No timestamps: who -> search -> review -> mark by board number -> skip."""
        from hoopsclip import session
        from hoopsclip.cli import main
        work = os.path.join(self.tmp, "sess")
        os.makedirs(work)
        ranges = PRESETS["green"]
        self.assertTrue(session.who(work, [self.src], ranges, n=2))
        self.assertTrue(os.path.exists(os.path.join(work, "who.jpg")))
        cands = session.search(work, [self.src], ranges)
        shots = [c for c in cands if c["kind"] == "my-shot"]
        self.assertTrue(shots and 1.0 <= shots[0]["t"] <= 2.5, cands)
        picked, board = session.review(work, batch=2)
        self.assertTrue(os.path.exists(board))
        for c in picked:
            self.assertTrue(os.path.exists(c["preview"]) and os.path.exists(c["strip"]))
        main(["mark", "1", "yes", "--note", "the shot", "--work", work])
        with open(os.path.join(work, "marks.json")) as fh:
            self.assertEqual(json.load(fh)["marks"][picked[0]["id"]]["verdict"], "yes")
        main(["skip", "game", "0", "0:05", "--work", work])
        self.assertEqual(session.review(work, batch=5, include_shown=True), ([], None))


if __name__ == "__main__":
    unittest.main()
