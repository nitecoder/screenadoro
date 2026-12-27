"""No GUI or clock delays are needed to exercise the preview timeline."""
import unittest

from pomodoro.timer import BELL, FLIGHT, TURN, Preview, digits


class TimerTests(unittest.TestCase):
    def setUp(self):
        self.timer = Preview()
        self.timer.toggle(0)

    def test_fade(self):
        self.assertEqual(digits(1492), ("25:00", "24:50", 0))
        self.assertAlmostEqual(digits(1490.6)[2], .5)
        self.assertEqual(digits(1490)[0], "24:50")
        self.assertEqual(digits(.1)[0], "00:10")
        self.assertEqual(digits(0), ("00:00", "00:00", 0))

    def test_change_speed_preserves_elapsed_time_and_reminders(self):
        t = self.timer
        t.sample(2)
        t.set_speed(60, 12)
        self.assertEqual(t.sample(12)[0].remaining, 1490)
        self.assertAlmostEqual(t.sample(13)[0].remaining, 1430)
        self.assertEqual(t.sample(32)[1], "five")
        t.set_speed(1, 32)
        frame, cue = t.sample(33)
        self.assertAlmostEqual(frame.remaining, 289)
        self.assertIsNone(cue)

    def test_change_speed_while_paused(self):
        t = self.timer
        t.sample(2)
        t.toggle(62)
        t.set_speed(60, 75)
        self.assertEqual(t.sample(100)[0].remaining, 1440)
        t.toggle(100)
        self.assertEqual(t.sample(101)[0].remaining, 1380)

    def test_cycle(self):
        t = self.timer
        self.assertEqual(t.sample(FLIGHT)[1], "start")
        self.assertEqual(t.sample(FLIGHT + 1200)[1], "five")
        self.assertIsNone(t.sample(FLIGHT + 1201)[1])
        self.assertEqual(t.sample(FLIGHT + 1500)[1], "done")
        now = FLIGHT + 1500 + BELL + .01
        t.sample(now)
        self.assertLess(t.sample(now + TURN / 2)[0].turn, .001)
        now += TURN + .01
        self.assertEqual(t.sample(now)[0].phase, "Break")
        self.assertEqual(t.sample(now + 270)[1], "ready")
        self.assertIsNone(t.sample(now + 271)[1])
        t.sample(now + 300)
        self.assertEqual(t.state, "Ready")
        self.assertEqual(t.sample(now + 900)[0].remaining, 0)
        t.toggle(now + 901)
        self.assertEqual(t.sample(now + 903)[1], "start")

    def test_pause_resume_and_drain(self):
        t = self.timer
        t.sample(FLIGHT)
        t.toggle(FLIGHT + 750)
        self.assertEqual(t.sample(1000)[0].progress, .5)
        t.toggle(1000)
        frame, _ = t.sample(1010)
        self.assertEqual(frame.remaining, 740)
        t.stop(frame, 1010)
        self.assertLess(t.sample(1010.5)[0].progress, frame.progress)
        self.assertEqual(t.sample(1012)[0].turn, 1)
        self.assertEqual(t.sample(1014)[0].phase, "Off")

    def test_demo_and_break_exit(self):
        t = Preview(60)
        t.toggle(0)
        t.sample(2)
        self.assertEqual(t.sample(27)[1], "done")
        t.sample(29)
        t.sample(31)
        frame, _ = t.sample(33)
        self.assertAlmostEqual(frame.progress, .4)
        t.stop(frame, 33)
        self.assertEqual(t.sample(34)[0].turn, 1)
        self.assertEqual(t.sample(35)[0].phase, "Off")
