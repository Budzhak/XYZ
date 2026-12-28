# -*- coding: utf-8 -*-
import importlib.util
import unittest
from pathlib import Path


spec = importlib.util.spec_from_file_location(
    "ventust", Path(__file__).resolve().parents[1] / "lib" / "xyz_ventust.py"
)
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)


class VentilationTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = v.breezart_6000()
        self.cfg = v.pair_config(self.a, self.b)

    def test_supply_below_return(self):
        self.assertEqual(v.pair_checks(self.cfg), ([], []))
        self.assertFalse(self.cfg.get("crossed"))
        self.assertEqual([self.cfg[k] for k in ("D", "W", "H")], [3960, 1250, 1590])
        self.assertEqual([q["D"] for q in v.physical_rows(self.cfg)], [3960, 2790])
        parts, _ = v.pair_solids(self.cfg)
        ports = [p["port"] for p in parts if "port" in p]
        positions = {}
        for p in ports:
            self.assertEqual((p["w"], p["h"]), (800, 500))
            _, y, z = v.offset(p["c"], p["n"], p["depth"])
            positions[p["supply"], p["inlet"]] = (y, z + 955)
        self.assertEqual(positions, {
            (True, True): (-2130, 700), (True, False): (2130, 605),
            (False, True): (960, 1400), (False, False): (-2130, 1400),
        })
        self.assertEqual(sum(p["inside"] for p in ports), 2)

    def test_supports(self):
        parts, _ = v.pair_solids(self.cfg)
        sheets = [p for p in parts if p["role"] == "frame"]
        self.assertEqual(len(sheets), 20 * 3)
        self.assertTrue(all(p["foot_hole"][2] > 0 for p in sheets))
        params = {k: value for k, value, _ in v.pair_params(self.cfg)[0]}
        self.assertEqual(params["db_Рама_Количество ножек"], 20)
        self.a["frame_profile"] = 240
        self.assertTrue(v.pair_checks(v.pair_config(self.a, self.b))[0])

    def test_dx_and_optional_drain(self):
        for disable in (False, True):
            self.a["sections"][3]["no_drain"] = disable
            cfg = v.pair_config(self.a, self.b)
            pipes = [p for p in v.pair_solids(cfg)[0] if p["role"] == "pipe"]
            self.assertEqual(len(pipes), 4 if disable else 5)
            self.assertEqual(sorted(p["diam"] for p in pipes if p["system"] == "Global"),
                             [12.7, 28.575])
            drains = [p["section"] for p in pipes if p["system"] == "Sanitary"]
            self.assertEqual(drains, [] if disable else [3])
            self.assertEqual(v._is_standard_6000(cfg), not disable)

    def test_defaults_still_crossed_and_on_rails(self):
        a, b = v.pair_track(0), v.pair_track(1)
        cfg = v.pair_config(a, b)
        self.assertTrue(cfg["crossed"])
        parts, _ = v.pair_solids(cfg)
        self.assertTrue(any(p["role"] == "frame" for p in parts))
        self.assertFalse(any("foot_polygon" in p for p in parts))
        self.assertTrue(all(p["port"]["inlet"] == bool(p["row"])
                            for p in parts if "port" in p))
        a.update(plate_straight=False, frame_kind=0)
        self.assertEqual(v.config_hash(cfg), v.config_hash(v.pair_config(a, b)))
