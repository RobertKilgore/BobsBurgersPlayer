import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from player.episodes import (
    Episode,
    LibraryError,
    format_episode_label,
    load_episode_title_lookup,
    load_library,
    parse_episode_filename,
    refresh_library_if_changed,
    save_library,
    scan_directory,
    sort_episodes,
)


class ParseEpisodeFilenameTests(unittest.TestCase):
    def test_parses_standard_season_episode_name(self):
        self.assertEqual(
            parse_episode_filename("Bobs Burgers - S01E02 - Crawl Space.mkv"),
            (1, 2, "Bobs Burgers Crawl Space"),
        )

    def test_parses_x_format_case_insensitively(self):
        self.assertEqual(parse_episode_filename("Show.2x03.Title.mp4"), (2, 3, "Show Title"))

    def test_parses_words_and_season_folder(self):
        self.assertEqual(
            parse_episode_filename("Episode 04 - Burgerboss.mp4", ["Season 01"]),
            (1, 4, "Burgerboss"),
        )

    def test_keeps_unmatched_name_as_title(self):
        self.assertEqual(parse_episode_filename("Pilot Special.mp4"), (None, None, "Pilot Special"))

    def test_season_folder_without_episode_number_stays_unmatched(self):
        self.assertEqual(
            parse_episode_filename("Holiday Special.mp4", ["Season 01"]),
            (None, None, "Holiday Special"),
        )


class EpisodeLibraryTests(unittest.TestCase):
    def test_sorts_numbered_episodes_before_unmatched_files(self):
        episodes = [
            Episode("special.mp4", "Special"),
            Episode("s2e1.mp4", "Second Season", 2, 1),
            Episode("s1e10.mp4", "Ten", 1, 10),
            Episode("s1e2.mp4", "Two", 1, 2),
        ]
        self.assertEqual(
            [episode.path for episode in sort_episodes(episodes)],
            ["s1e2.mp4", "s1e10.mp4", "s2e1.mp4", "special.mp4"],
        )

    def test_scans_supported_files_and_ignores_other_files(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            season_directory = root / "Season 01"
            season_directory.mkdir()
            (season_directory / "Episode 02 - Topsy.mp4").write_bytes(b"video")
            (season_directory / "Holiday Special.mp4").write_bytes(b"video")
            (season_directory / "notes.txt").write_text("not a video", encoding="utf-8")
            (root / "Pilot.mkv").write_bytes(b"video")

            episodes = scan_directory(root, title_lookup={})

        self.assertEqual(
            [episode.path for episode in episodes],
            ["Season 01/Episode 02 - Topsy.mp4", "Season 01/Holiday Special.mp4", "Pilot.mkv"],
        )
        self.assertEqual((episodes[0].season, episodes[0].episode, episodes[0].title), (1, 2, "Topsy"))

    def test_scanner_uses_local_title_lookup_over_filename_text(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / "S01E02.mkv").write_bytes(b"video")

            episodes = scan_directory(root, title_lookup={(1, 2): "Crawl Space"})

        self.assertEqual(episodes[0].title, "Crawl Space")
        self.assertEqual(format_episode_label(episodes[0]), "S01E02: Crawl Space")

    def test_default_lookup_contains_first_and_fourteenth_season_titles(self):
        titles = load_episode_title_lookup()

        self.assertEqual(titles[(1, 1)], "Human Flesh")
        self.assertIn((14, 13), titles)

    def test_reports_missing_media_directory(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            missing = Path(temporary_directory) / "missing"
            with self.assertRaises(FileNotFoundError):
                scan_directory(missing, title_lookup={})

    def test_saves_and_loads_library_with_relative_paths(self):
        episodes = [Episode("Season 01/S01E01.mp4", "Human Corrected Title", 1, 1)]
        with tempfile.TemporaryDirectory() as temporary_directory:
            library_path = Path(temporary_directory) / "nested" / "library.json"
            save_library(episodes, library_path)
            loaded = load_library(library_path)
            payload = json.loads(library_path.read_text(encoding="utf-8"))

        self.assertEqual(loaded, episodes)
        self.assertEqual(payload["episodes"][0]["path"], "Season 01/S01E01.mp4")

    def test_refresh_creates_and_preserves_empty_library(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            library_path = root / "data" / "library.json"

            self.assertTrue(refresh_library_if_changed(root, library_path))
            first_contents = library_path.read_text(encoding="utf-8")
            self.assertEqual(load_library(library_path), [])

            self.assertFalse(refresh_library_if_changed(root, library_path))
            self.assertEqual(library_path.read_text(encoding="utf-8"), first_contents)

    def test_refresh_with_missing_media_root_keeps_valid_library(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            missing_media = root / "not-mounted"
            library_path = root / "library.json"
            episodes = [Episode("S01E01.mkv", "Episode 1", 1, 1)]
            save_library(episodes, library_path)

            self.assertFalse(refresh_library_if_changed(missing_media, library_path))
            self.assertEqual(load_library(library_path), episodes)

    def test_refresh_with_missing_media_root_creates_empty_library(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            missing_media = root / "not-mounted"
            library_path = root / "library.json"

            self.assertTrue(refresh_library_if_changed(missing_media, library_path))

            self.assertEqual(load_library(library_path), [])

    def test_refresh_preserves_library_when_directory_walk_fails(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            library_path = root / "library.json"
            episodes = [Episode("S01E01.mkv", "Episode 1", 1, 1)]
            save_library(episodes, library_path)

            def failing_walk(_root, onerror):
                onerror(OSError("media device disappeared"))
                return iter(())

            with patch("player.episodes.os.walk", side_effect=failing_walk):
                self.assertFalse(refresh_library_if_changed(root, library_path))

            self.assertEqual(load_library(library_path), episodes)

    def test_refresh_rebuilds_library_when_media_file_set_changes(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            library_path = root / "library.json"
            first_media = root / "S01E01.mkv"
            first_media.write_bytes(b"video")

            self.assertTrue(refresh_library_if_changed(root, library_path))
            first_media.unlink()
            (root / "S01E02.mkv").write_bytes(b"video")

            self.assertTrue(refresh_library_if_changed(root, library_path))
            self.assertEqual([episode.path for episode in load_library(library_path)], ["S01E02.mkv"])

    def test_refresh_rebuilds_invalid_library(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            library_path = root / "library.json"
            library_path.write_text("{", encoding="utf-8")
            (root / "S01E01.mkv").write_bytes(b"video")

            self.assertTrue(refresh_library_if_changed(root, library_path))

            self.assertEqual([episode.path for episode in load_library(library_path)], ["S01E01.mkv"])

    def test_rejects_malformed_library_json(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            library_path = Path(temporary_directory) / "library.json"
            library_path.write_text("{", encoding="utf-8")
            with self.assertRaises(LibraryError):
                load_library(library_path)

    def test_rejects_invalid_episode_path(self):
        with self.assertRaises(ValueError):
            Episode("../outside.mp4", "Outside")


if __name__ == "__main__":
    unittest.main()
