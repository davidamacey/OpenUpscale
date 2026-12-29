"""A name from a browser is only text: whatever it says, the file stays in the folder of its upload."""

import pytest
from app.services.upload_names import MAX_LEVELS, MAX_PART_BYTES, numbered, safe_path


@pytest.mark.parametrize(
    ("name", "stored"),
    [
        ("Trip/Day 1/a.jpg", "Trip/Day 1/a.jpg"),
        ("../../etc/passwd", "etc/passwd"),
        ("Trip/../../b.jpg", "b.jpg"),
        ("/abs/a.jpg", "abs/a.jpg"),
        ("..", "file"),
        ("", "file"),
        (" / ", "file"),
        (".ssh/.config", "_ssh/_config"),
        ("C:\\Users\\a.jpg", "C:_Users_a.jpg"),
        ("line\nbreak\t.jpg", "line_break_.jpg"),
        ("nul\0.jpg", "nul_.jpg"),
        ('it\'s "a" $(x).jpg', 'it\'s "a" $(x).jpg'),
        ("-rf.jpg", "-rf.jpg"),
        ("safe\u202egpj.exe", "safe_gpj.exe"),
        ("narrow\u202fspace.jpg", "narrow space.jpg"),
        ("e\u0301.jpg", "\u00e9.jpg"),
        ("\ud800.jpg", "_.jpg"),
    ],
)
def test_a_name_becomes_a_path_below_the_folder(name, stored):
    assert str(safe_path(name)) == stored


@pytest.mark.parametrize("letter", ["a", "\u00e4", "\u5199"])
def test_a_long_name_is_cut_between_letters_and_keeps_its_ending(letter):
    part = str(safe_path(letter * 300 + ".jpeg"))
    assert MAX_PART_BYTES - 4 < len(part.encode()) <= MAX_PART_BYTES
    assert part.strip(letter) == ".jpeg"


def test_a_deep_path_keeps_the_file_and_the_first_folders():
    path = safe_path("/".join("abcdefghij") + "/x.jpg")
    assert str(path) == "a/b/c/d/e/x.jpg"
    assert len(path.parts) == MAX_LEVELS


def test_a_second_file_of_the_same_name_gets_a_number():
    assert numbered(safe_path("Trip/a.b.jpg"), 2) == "Trip/a.b (2).jpg"
