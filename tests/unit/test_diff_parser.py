"""Per-file split of a git unified diff, with +/- counts."""

from orion_api.services.diff_parser import MAX_PATCH_BYTES, parse_unified_diff

MODIFIED = """\
diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1,4 +1,5 @@
 import os
-import sys
+import json
+import re
\x20
 def main():
@@ -20,3 +21,2 @@ def main():
     run()
-    cleanup()
-    exit(0)
+    exit(0)
"""

ADDED = """\
diff --git a/new file.txt b/new file.txt
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/new file.txt
@@ -0,0 +1,2 @@
+one
+two
\\ No newline at end of file
"""

DELETED = """\
diff --git a/old.txt b/old.txt
deleted file mode 100644
index 4444444..0000000
--- a/old.txt
+++ /dev/null
@@ -1,3 +0,0 @@
-a
-b
-c
"""

RENAMED_WITH_EDIT = """\
diff --git a/lib/a.py b/lib/b.py
similarity index 90%
rename from lib/a.py
rename to lib/b.py
index 5555555..6666666 100644
--- a/lib/a.py
+++ b/lib/b.py
@@ -1 +1 @@
-x = 1
+x = 2
"""

PURE_RENAME = """\
diff --git a/one.md b/two.md
similarity index 100%
rename from one.md
rename to two.md
"""

BINARY = """\
diff --git a/logo.png b/logo.png
index 7777777..8888888 100644
Binary files a/logo.png and b/logo.png differ
"""

MODE_ONLY = """\
diff --git a/run.sh b/run.sh
old mode 100644
new mode 100755
"""

QUOTED = """\
diff --git "a/caf\\303\\251.txt" "b/caf\\303\\251.txt"
index 9999999..aaaaaaa 100644
--- "a/caf\\303\\251.txt"
+++ "b/caf\\303\\251.txt"
@@ -1 +1 @@
-old
+new
"""


def parse(text):
    files, omitted = parse_unified_diff(text)
    assert not omitted
    return {f.path: f for f in files}


def test_modified_file_counts_every_hunk_and_keeps_only_the_hunks_in_the_patch():
    f = parse(MODIFIED)["src/app.py"]
    assert (f.status, f.additions, f.deletions) == ("modified", 3, 3)
    assert f.patch.startswith("@@ -1,4 +1,5 @@")
    assert "index 1111111" not in f.patch and "--- a/src/app.py" not in f.patch


def test_added_and_deleted_files_and_the_no_newline_marker_is_not_counted():
    files = parse(ADDED + DELETED)
    assert (files["new file.txt"].status, files["new file.txt"].additions, files["new file.txt"].deletions) == (
        "added", 2, 0,
    )
    assert (files["old.txt"].status, files["old.txt"].additions, files["old.txt"].deletions) == ("deleted", 0, 3)


def test_renames_keep_the_old_path_with_or_without_content_changes():
    files = parse(RENAMED_WITH_EDIT + PURE_RENAME)
    edited = files["lib/b.py"]
    assert (edited.status, edited.old_path, edited.additions, edited.deletions) == ("renamed", "lib/a.py", 1, 1)
    pure = files["two.md"]
    assert (pure.status, pure.old_path, pure.additions, pure.deletions, pure.patch) == ("renamed", "one.md", 0, 0, "")


def test_binary_and_mode_only_changes_have_no_patch_lines():
    files = parse(BINARY + MODE_ONLY)
    assert files["logo.png"].binary and files["logo.png"].patch == ""
    assert (files["run.sh"].status, files["run.sh"].additions, files["run.sh"].deletions) == ("modified", 0, 0)
    assert not files["run.sh"].binary


def test_quoted_non_ascii_paths_are_decoded():
    assert "café.txt" in parse(QUOTED)


def test_several_files_stay_in_order_and_empty_input_gives_nothing():
    files, omitted = parse_unified_diff(MODIFIED + ADDED + DELETED)
    assert [f.path for f in files] == ["src/app.py", "new file.txt", "old.txt"] and not omitted
    assert parse_unified_diff("") == ([], False)
    assert parse_unified_diff("not a diff at all\n") == ([], False)


def test_oversized_patch_is_cut_on_a_line_boundary_but_counts_stay_exact():
    lines = ["diff --git a/big.txt b/big.txt", "--- a/big.txt", "+++ b/big.txt", "@@ -0,0 +1,40000 @@"]
    lines += [f"+line number {n} " + "x" * 20 for n in range(40000)]
    f = parse_unified_diff("\n".join(lines))[0][0]
    assert f.additions == 40000 and f.truncated
    assert len(f.patch.encode()) <= MAX_PATCH_BYTES
    assert all(line.startswith(("+", "@@")) for line in f.patch.splitlines())


def test_file_count_limit_reports_omitted_files():
    text = "".join(f"diff --git a/f{n}.txt b/f{n}.txt\n--- a/f{n}.txt\n+++ b/f{n}.txt\n@@ -1 +1 @@\n-a\n+b\n" for n in range(5))
    files, omitted = parse_unified_diff(text, max_files=3)
    assert len(files) == 3 and omitted


def _crlf_rewrite_diff() -> str:
    """What Git reports when a 4-line LF file is saved back as CRLF with one line really changed."""
    removed = ["-import os", "-import sqlite3", "-", "-print('a')"]
    added = ["+import os\r", "+import json\r", "+\r", "+print('a')\r"]
    return "\n".join(
        [
            "diff --git a/app.py b/app.py",
            "index 1..2 100644",
            "--- a/app.py",
            "+++ b/app.py",
            "@@ -1,4 +1,4 @@",
            *removed,
            *added,
            "",
        ]
    )


def test_a_file_saved_with_other_line_endings_only_shows_the_lines_that_really_changed():
    [file], _ = parse_unified_diff(_crlf_rewrite_diff())
    assert (file.additions, file.deletions) == (1, 1)
    assert file.patch.split("\n") == [
        "@@ -1,4 +1,4 @@",
        " import os",
        "-import sqlite3",
        "+import json",
        " ",
        " print('a')",
    ]
    assert "\r" not in file.patch


def test_a_diff_with_only_line_ending_changes_has_no_line_changes():
    diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,2 +1,2 @@\n-a\n-b\n+a\r\n+b\r\n"
    [file], _ = parse_unified_diff(diff)
    assert (file.additions, file.deletions) == (0, 0)
    assert file.patch.split("\n") == ["@@ -1,2 +1,2 @@", " a", " b"]


def test_ordinary_diffs_are_left_alone_and_odd_separators_in_code_do_not_split_lines():
    diff = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-x = 'a\u2028b'\n+x = 'c\u2028d'\n"
    [file], _ = parse_unified_diff(diff)
    assert file.patch.split("\n") == ["@@ -1 +1 @@", "-x = 'a\u2028b'", "+x = 'c\u2028d'"]
