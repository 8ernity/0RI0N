"""Edits keep each file's own line endings, so Git sees only the lines that changed."""

import asyncio

from orion_worker.sandbox import LocalIsolatedSandboxAdapter, encode_for_file


def test_encoding_follows_the_existing_file():
    assert encode_for_file("a\nb\n", b"x\ny\n") == b"a\nb\n"
    assert encode_for_file("a\nb\n", b"x\r\ny\r\n") == b"a\r\nb\r\n"
    assert encode_for_file("a\r\nb\r\n", b"x\ny\n") == b"a\nb\n"
    assert encode_for_file("a\r\nb\r\n", b"x\r\ny\r\n") == b"a\r\nb\r\n"


def test_new_empty_and_mixed_files_are_stored_as_given():
    assert encode_for_file("a\nb\n", None) == b"a\nb\n"
    assert encode_for_file("a\r\nb\n", b"") == b"a\r\nb\n"
    assert encode_for_file("a\nb\n", b"x\r\ny\nz\n") == b"a\nb\n"
    assert encode_for_file("h\u00e9\n", None) == "h\u00e9\n".encode()


def test_editing_a_file_in_a_sandbox_keeps_its_line_endings(tmp_path):
    adapter = LocalIsolatedSandboxAdapter(base_dir=tmp_path)

    async def run() -> tuple[bytes, bytes, bytes]:
        sandbox_id = await adapter.create("eol-test", "sha256:test", {})
        root = adapter.active_sandboxes[sandbox_id]
        (root / "lf.txt").write_bytes(b"one\ntwo\n")
        (root / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
        await adapter.edit(sandbox_id, "lf.txt", "one\nTWO\n")
        await adapter.edit(sandbox_id, "crlf.txt", "one\nTWO\n")
        await adapter.edit(sandbox_id, "new.txt", "fresh\n")
        return (root / "lf.txt").read_bytes(), (root / "crlf.txt").read_bytes(), (root / "new.txt").read_bytes()

    lf, crlf, fresh = asyncio.run(run())
    assert lf == b"one\nTWO\n"
    assert crlf == b"one\r\nTWO\r\n"
    assert fresh == b"fresh\n"
