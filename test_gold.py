"""python3 -m unittest test_gold"""
import datetime as dt
import json
import os
import sys
import types
import unittest
from unittest import mock

import flight_tracker as ft
import gold_tracker as g

OFFICIAL = "".join('<span class="djg-ratecard__karat">%s</span>\n <strong data-rate="%s">%s</strong>' % (k, v, v) for k, v in
                   (("24K", "438.25"), ("22K", "405.75"), ("21K", "389.25"), ("18K", "333.50"), ("14K", "260.25")))
BACKUP = '&quot;goldRates&quot;:{&quot;date&quot;:&quot;December 26, 2026 12:45:01&quot;' + "".join(
    ',{"type":"%s","morning":"%s","afternoon":"%s","evening":"","yesterday":"1.00"}' % x for x in
    (("24K", "430.00", "438.25"), ("22K", "400.00", "405.75"), ("18K", "330.00", "333.50"), ("14K", "258.00", "260.25")))
NOW = {"22": 405.75, "24": 438.25}


def at(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=ft.GST)


def rates(p22):
    p24 = p22 * 1.0801
    return {"22": p22, "24": round(p24, 2)}


class Gold(unittest.TestCase):
    def setUp(self):
        self.data, self.sent, self.online = {}, [], True

    def step(self, when, p22, **settings):
        self.sent = []

        def send(items):
            self.sent += items if self.online else []
            return len(items) if self.online else 0
        self.news = g.run(self.data, dict({"morning": False}, **settings), rates(p22), when, send, "u")
        return [i["tag"] for i in self.sent]

    def test_pages(self):
        self.assertEqual(g.parse_official(OFFICIAL), NOW)
        self.assertEqual(g.parse_backup(BACKUP, at(26, 9).date()), NOW)
        with self.assertRaises(ValueError):
            g.parse_backup(BACKUP, at(27, 9).date())

    def test_fetch(self):
        def web(official, backup):
            return lambda u: official if u == g.OFFICIAL else backup
        now = at(26, 13)
        self.assertEqual(g.fetch(NOW, now, web(OFFICIAL, "")), NOW)
        self.assertEqual(g.fetch(NOW, now, web("maintenance", BACKUP)), NOW)
        self.assertEqual(g.fetch(rates(500), now, web(OFFICIAL, BACKUP)), NOW)  # big jump, both agree
        for bad in (web("", ""), web(OFFICIAL.replace("405.75", "40.57"), "")):
            with self.assertRaises(ValueError):
                g.fetch(NOW, now, bad)
        with self.assertRaises(ValueError):
            g.fetch(rates(500), now, web(OFFICIAL, ""))

    def test_target_once_until_it_leaves_or_changes(self):
        t = {"targets": {"22": {"below": 400, "above": 410}}, "move": {"first": 0}}
        self.assertEqual(self.step(at(26, 9), 405, **t), [])
        self.assertEqual(self.step(at(26, 10), 400, **t), ["gold-22-below"])
        self.assertTrue(self.sent[0]["sound"])
        self.assertEqual(self.step(at(26, 11), 399, **t), [])
        self.assertEqual(self.step(at(26, 12), 401, **t), [])
        self.assertEqual(self.step(at(26, 13), 399, **t), ["gold-22-below"])
        t["targets"]["22"]["below"] = 399.5
        self.assertEqual(self.step(at(26, 14), 399, **t), ["gold-22-below"])
        self.assertEqual(self.step(at(26, 15), 410.5, **t), ["gold-22-above"])

    def test_unsent_and_quiet_hours_are_sent_later(self):
        t = {"targets": {"22": {"below": 400}}, "move": {"first": 0}}
        self.assertEqual(self.step(at(26, 1), 399, **t), [])
        self.online = False
        self.step(at(26, 7, 3), 399, **t)
        self.online = True
        self.assertEqual(self.step(at(26, 7, 13), 399, **t), ["gold-22-below"])

    def test_moves(self):
        self.assertEqual(self.step(at(26, 9), 410), [])
        self.assertEqual(self.step(at(26, 12), 400.5), [])
        self.assertEqual(self.step(at(26, 14), 400), ["gold-move"])
        self.assertIn("fell 10.00", self.sent[0]["title"])
        self.assertNotIn("sound", self.sent[0])
        self.assertEqual(self.step(at(26, 15), 396), [])
        self.assertEqual(self.step(at(26, 16), 395), ["gold-move"])   # 5 more
        self.assertEqual(self.step(at(26, 18), 400), ["gold-move"])   # 5 back up
        self.assertIn("rose 5.00", self.sent[0]["title"])
        self.assertEqual(self.step(at(27, 19), 401), [])              # a day later: 10 again

    def test_slow_moves_are_quiet_and_overnight_moves_count(self):
        for d in range(5):
            self.assertEqual(self.step(at(20 + d, 9), 410 - 4 * d), [])
        self.assertEqual(self.step(at(24, 23), 394), [])
        self.assertEqual(self.step(at(26, 8), 383), ["gold-move"])  # the old price was still in force 24 h ago

    def test_morning(self):
        m = {"morning": True}
        self.step(at(25, 9), 405, **m)
        self.assertEqual(self.step(at(26, 8, 3), 405, **m), [])
        self.assertEqual(self.step(at(26, 8, 13), 403, **m), ["gold-morning"])
        self.assertNotIn("sound", self.sent[0])
        self.assertIn("\u25bc 2.00", self.sent[0]["title"])
        self.assertEqual(self.step(at(26, 9, 3), 402, **m), [])
        self.assertEqual(self.step(at(27, 8, 3), 402, **m), [])
        self.assertEqual(self.step(at(27, 9, 3), 402, **m), ["gold-morning"])
        self.assertIn("no change", self.sent[0]["title"])

    def test_only_targets_make_a_sound(self):
        got, mod = [], types.ModuleType("pywebpush")
        mod.webpush, mod.WebPushException = lambda data, **k: got.append(json.loads(data)), OSError
        with mock.patch.dict(sys.modules, pywebpush=mod):
            ft.send_webpush({"push": {"subs": [{"endpoint": "a"}]}}, {"VAPID_PRIVATE_KEY": "k"},
                            [{"title": "summary"}, {"title": "target", "sound": True}], log=lambda *a: None)
        self.assertEqual(got, [{"title": "summary", "silent": True}, {"title": "target", "silent": False}])

    def test_recipients(self):
        travel = {"vapid_public": "K" * 80, "subs": [{"endpoint": "a"}, {"endpoint": "b"}]}
        gold = {"subs": [{"endpoint": "g", "v": "K" * 16, "replaces": "a"}]}
        ends = lambda s: [x["endpoint"] for x in g.recipients(s, travel)]
        self.assertEqual(ends(gold), ["g", "b"])
        self.assertEqual(ends({}), ["a", "b"])
        gold["subs"][0]["v"] = "old"
        self.assertEqual(ends(gold), ["a", "b"])

    def test_scriptable_files_match_their_scripts(self):
        for name, js in (("Gold", "widget.js"),):
            folder = os.path.join(g.HERE, "docs", "gold")
            with open(os.path.join(folder, name + ".scriptable"), encoding="utf-8") as f, \
                    open(os.path.join(folder, js), encoding="utf-8") as src:
                self.assertEqual(json.load(f)["script"], src.read())

    def test_saves_only_news(self):
        self.step(at(26, 9), 405)
        self.assertTrue(self.news)
        self.step(at(26, 9, 10), 405)
        self.assertFalse(self.news)
        self.step(at(26, 9, 20), 405.25)
        self.assertTrue(self.news)
        self.step(at(26, 10, 20), 405.25)
        self.assertTrue(self.news)


if __name__ == "__main__":
    unittest.main()
