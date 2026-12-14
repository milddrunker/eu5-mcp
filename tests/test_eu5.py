"""Synthetic EU5 projections. Neither the game nor a decoder is started."""

from __future__ import annotations

import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch
from zipfile import ZIP_DEFLATED, ZipFile

from eu5_mcp import eu5

SAVE = rb"""SAV0200000000000004000000000000
metadata={ version="1.4.7" date=1501.12.5 save_label="private } #" }
played_country={name="do not display" country=125}
unused={name="escapes \" and { nesting" # }}}
    color=rgb { 2 55 104 } }
countries={
  tags={9=ABC 125=XYZ}
  database={
    0=none 9={ currency_data={gold=0} }
    125={
      government={court={ignored={}}} capital=902
      currency_data={gold=80.375 prestige=-2.5 stability=0}
      economy={income = 13.9 expense = 15.1 monthly_gold=-3}
      owned_locations={901 902 903} great_power_rank=27
    }
  }
}
locations={901={owner=125} 902={owner=125 control=0.7 development=2.8 tax=3}}
"""


class Eu5Test(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.path = self.folder / "slot & 2.eu5"
        self.path.write_bytes(SAVE)

    def test_projects_only_selected_fields(self):
        snapshot = eu5.read_state(self.path)
        self.assertFalse(snapshot["live"])
        self.assertEqual(snapshot["country"]["id"], "125")
        self.assertEqual(snapshot["country"]["tag"], "XYZ")
        self.assertEqual(snapshot["country"]["owned_location_count"], 3)
        self.assertEqual(snapshot["date"], "1501.12.5")
        self.assertEqual(snapshot["version"], "1.4.7")
        self.assertEqual(snapshot["currency"]["gold"], 80.375)
        self.assertEqual(snapshot["currency"]["stability"], 0)
        self.assertEqual(snapshot["capital"]["control"], 0.7)
        self.assertEqual(snapshot["economy"]["income_less_expense"], -1.2)
        self.assertEqual(snapshot["economy"]["monthly_gold"], -3)
        public = json.dumps(snapshot, allow_nan=False)
        self.assertNotIn("private", public)
        self.assertNotIn("do not display", public)
        self.assertNotIn(self.path.name, public)
        self.assertEqual(self.path.read_bytes(), SAVE)

    def test_explicit_id_and_tag(self):
        a = eu5.read_state(self.path, "abc")
        b = eu5.read_state(self.path, "9")
        self.assertEqual(a, b)
        self.assertEqual(a["currency"], {"gold": 0})
        self.assertNotIn("income_less_expense", a["economy"])
        with self.assertRaises(ValueError):
            eu5.read_state(self.path, "FAKE")
        with self.assertRaises(ValueError):
            eu5.read_state(self.path, "../x")

    def test_latest_direct_save_and_tag_from_definition(self):
        path = self.folder / "current.eu5"
        path.write_bytes(
            b"played_countries={ {country=20} } date=1555.1.1 "
            b"countries={20={definition=QQQ currency_data={prestige=1}}}"
        )
        os.utime(self.path, (1_600_000_000, 1_600_000_000))
        self.assertEqual(eu5.read_state(self.folder)["country"]["tag"], "QQQ")
        self.assertEqual(eu5.read_state(path, "qqq")["country"]["id"], "20")

    def test_ambiguous_or_missing_player_needs_explicit_selection(self):
        for players in (
            b"",
            b"played_country={country=9} played_country={country=125}",
        ):
            self.path.write_bytes(players + b" countries={database={9={capital=1}}}")
            with self.assertRaisesRegex(ValueError, "Specify"):
                eu5.read_state(self.path)
            self.assertEqual(eu5.read_state(self.path, "9")["country"]["capital"], 1)

    def test_zip_with_prefix_is_read_without_extracting(self):
        self.path.write_bytes(b"SAV0203000000000006000000000000\n\x00\x00")
        with ZipFile(self.path, "a", ZIP_DEFLATED) as archive:
            archive.writestr("gamestate", SAVE.split(b"\n", 1)[1])
            archive.writestr("../stray", "no")
        state = eu5.read_state(self.path)
        self.assertEqual(state["encoding"], "zip_text")
        self.assertEqual(state["currency"]["gold"], 80.375)
        self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_archive_limit_and_missing_member(self):
        with ZipFile(self.path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("other", "data")
        with self.assertRaises(ValueError):
            eu5.read_state(self.path)
        with ZipFile(self.path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("gamestate", SAVE + b" " * 16384)
        with (
            patch.object(eu5, "_LIMIT", 8192),
            self.assertRaisesRegex(ValueError, "bounded"),
        ):
            eu5.read_state(self.path)

    def test_unstable_save_is_rejected(self):
        def while_reading(path):
            path.write_bytes(SAVE + b"\n")
            return bytearray(SAVE), "text"

        with (
            patch.object(eu5, "_load", side_effect=while_reading),
            self.assertRaisesRegex(ValueError, "changed"),
        ):
            eu5.read_state(self.path)

    def test_same_save_is_not_decoded_for_each_screenshot(self):
        with patch.object(eu5, "_load", wraps=eu5._load) as load:
            first = eu5.read_state(self.path)
            first["currency"]["gold"] = -1
            self.assertEqual(eu5.read_state(self.path)["currency"]["gold"], 80.375)
            self.assertEqual(load.call_count, 1)
            self.path.write_bytes(SAVE.replace(b"80.375", b"42"))
            self.assertEqual(eu5.read_state(self.path)["currency"]["gold"], 42)
            self.assertEqual(load.call_count, 2)

    def test_truncated_or_unsupported_records(self):
        for data in (
            b"",
            SAVE.rstrip()[:-1],
            SAVE + b'bad="',
            b"metadata={date=1200.1.1}",
            b"played_country={country=9} countries={9={economy={income=nan}}}",
        ):
            with self.subTest(length=len(data)):
                self.path.write_bytes(data)
                with self.assertRaises(ValueError):
                    eu5.read_state(self.path)

    def test_decoder_is_explicit_and_shell_free(self):
        self.path.write_bytes(b"SAV0203000000000006000000000000\n\x00\x01")
        with (
            patch.dict(os.environ, {"EU5_RAKALY": "rakaly.exe"}),
            self.assertRaisesRegex(ValueError, "EU5_RAKALY"),
        ):
            eu5.read_state(self.path)
        fake = self.folder / "rakaly.exe"
        fake.touch()
        proc = MagicMock()
        proc.stdout = BytesIO(SAVE)
        proc.wait.return_value = 0
        with (
            patch.dict(os.environ, {"EU5_RAKALY": str(fake)}),
            patch.object(eu5.subprocess, "Popen") as popen,
        ):
            popen.return_value.__enter__.return_value = proc
            self.assertEqual(eu5.read_state(self.path)["encoding"], "rakaly")
            self.assertEqual(
                popen.call_args.args[0],
                [str(fake), "melt", "--to-stdout", str(self.path.resolve())],
            )
            self.assertFalse(popen.call_args.kwargs["shell"])
            proc.wait.return_value = 1
            self.path.write_bytes(self.path.read_bytes() + b"damaged")
            proc.stdout = BytesIO(SAVE)
            with self.assertRaisesRegex(ValueError, "Rakaly"):
                eu5.read_state(self.path)

    def test_named_controls(self):
        self.assertEqual(eu5.COMMANDS["economy"], ("f2",))
        self.assertEqual(eu5.COMMANDS["toggle_pause"], ("space",))
        self.assertTrue(all(len(keys) == 1 for keys in eu5.COMMANDS.values()))


if __name__ == "__main__":
    unittest.main()
