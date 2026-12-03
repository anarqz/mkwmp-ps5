"""Tests for the builder's helpers that need no window, no WSL and no PS5:  python3 -m unittest discover builder/tests

The FTP logic runs against FakeFtp, a stand-in for ftplib.FTP with an in-memory file system."""
import ftplib
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mkwmp_ps5_builder as b  # noqa: E402


class FakeConn:
    def __init__(self, ftp, path, offset):
        self.ftp, self.path = ftp, path
        data = ftp.files.setdefault(path, bytearray())
        del data[offset:]                                   # STOR from REST: the server continues at offset

    def sendall(self, buf):
        self.ftp.files[self.path].extend(buf)

    def close(self):
        pass


class FakeFtp:
    """Enough of ftplib.FTP for Ps5Ftp: files {path: bytearray}, dirs {path}."""

    def __init__(self, files=None, dirs=(), mlsd=True, rest=True):
        self.files = {k: bytearray(v) for k, v in (files or {}).items()}
        self.dirs = {"/"} | set(dirs)
        self.has_mlsd, self.has_rest = mlsd, rest
        self.commands = []

    def voidcmd(self, cmd):
        self.commands.append(cmd)

    def voidresp(self):
        return "226 ok"

    def size(self, path):
        if path not in self.files:
            raise ftplib.error_perm("550 no such file")
        return len(self.files[path])

    cur = "/"

    def cwd(self, path):
        if path not in self.dirs:
            raise ftplib.error_perm("550 no such folder")
        self.cur = path

    def mkd(self, path):
        self.dirs.add(path)

    def rename(self, src, dst):
        self.commands.append(f"RNFR {src} RNTO {dst}")
        if src in self.files:
            self.files[dst] = self.files.pop(src)
        elif src in self.dirs:
            self.dirs = {dst + d[len(src):] if d == src or d.startswith(src + "/") else d for d in self.dirs}
        else:
            raise ftplib.error_perm("550")

    def _children(self, path):
        pre = path.rstrip("/") + "/"
        names = {}
        for p, data in self.files.items():
            if p.startswith(pre) and "/" not in p[len(pre):]:
                names[p[len(pre):]] = {"type": "file", "size": str(len(data))}
        for d in self.dirs:
            if d.startswith(pre) and d != pre and "/" not in d[len(pre):]:
                names[d[len(pre):]] = {"type": "dir"}
        return names

    def mlsd(self, path="", facts=()):
        # as the PS5's ftpsrv v0.22: the path is ignored, the current folder is listed
        if not self.has_mlsd:
            raise ftplib.error_perm("500 unknown command")
        yield ".", {"type": "cdir"}
        yield from self._children(self.cur).items()

    def retrlines(self, cmd, callback):
        # LIST of the current folder in Unix form, as ftpsrv answers it (no NLST there: 502)
        assert cmd == "LIST", cmd
        callback("drwxrwxrwx 2 0 0 65536 Dec 03 17:42 .")
        for name, f in self._children(self.cur).items():
            kind = "d" if f["type"] == "dir" else "-"
            callback(f"{kind}rwxrwxrwx 1 0 0 {f.get('size', 65536)} Dec 03 16:15 {name}")

    def transfercmd(self, cmd, rest=None):
        verb, path = cmd.split(" ", 1)
        self.commands.append(cmd + (f" REST {rest}" if rest else ""))
        if rest and not self.has_rest:
            raise ftplib.error_perm("502 REST not implemented")
        if verb == "APPE":
            return FakeConn(self, path, len(self.files.get(path, b"")))
        return FakeConn(self, path, rest or 0)

    def sendcmd(self, cmd):
        raise ftplib.error_perm("500 unknown")

    def quit(self):
        pass


class Paths(unittest.TestCase):
    def test_drive(self):
        self.assertEqual(b.win_to_wsl(r"C:\Users\me\Mario Kart World.nup"), "/mnt/c/Users/me/Mario Kart World.nup")
        self.assertEqual(b.win_to_wsl("d:/games/x.nup"), "/mnt/d/games/x.nup")
        self.assertEqual(b.win_to_wsl("E:\\"), "/mnt/e")

    def test_wsl_share(self):
        self.assertEqual(b.win_to_wsl(r"\\wsl$\Ubuntu-24.04\root\x.nup"), "/root/x.nup")
        self.assertEqual(b.win_to_wsl(r"\\wsl.localhost\ubuntu-24.04\home\a b"), "/home/a b")
        self.assertIsNone(b.win_to_wsl(r"\\wsl$\Debian\root\x.nup"))
        self.assertIsNone(b.win_to_wsl(r"\\nas\share\x.nup"))

    def test_wsl_output(self):
        self.assertEqual(b.parse_distros(b.decode_wsl_output("Ubuntu-24.04\r\nDebian\r\n".encode("utf-16-le"))),
                         ["Ubuntu-24.04", "Debian"])
        self.assertEqual(b.parse_distros(b.decode_wsl_output(b"\xff\xfe" + "Ubuntu\n".encode("utf-16-le"))),
                         ["Ubuntu"])
        self.assertEqual(b.decode_wsl_output(b"plain utf-8\n"), "plain utf-8\n")

    def test_command(self):
        cmd = b.linux_command(b.RUN_BUILD, "/mnt/c/repo", "/mnt/c/a b.nup")
        self.assertEqual(cmd[-3:], ["mkwmp-builder", "/mnt/c/repo", "/mnt/c/a b.nup"])
        self.assertIn("tr -d '\\r'", b.RUN_BUILD)


class Progress(unittest.TestCase):
    def test_steps(self):
        p = b.BuildProgress()
        self.assertEqual(p.fraction(), 0.0)
        p.feed("==> sync /mnt/c/x -> /work")
        self.assertEqual(p.step, "sync")
        self.assertEqual(p.fraction(), 0.0)
        p.feed("    done in 12 s")
        p.feed("==> uvsync")
        before = p.fraction()
        p.feed("==> game version 190 (build/generated-190)")
        self.assertEqual(p.version, "1.9.0")
        self.assertEqual(p.step, "uvsync")              # the version line is not a step
        p.feed("==> gen")
        self.assertGreater(p.fraction(), before)
        p.feed("==> build")
        p.feed("==> BUILT: Mario Kart World 190, staged in /x")
        self.assertTrue(p.built)
        p.feed("==> package")
        self.assertLess(p.fraction(), 1.0)
        self.assertEqual(p.fraction(finished=True), 1.0)
        self.assertEqual(p.label(), b.STEP_LABELS["package"])

    def test_failure(self):
        p = b.BuildProgress()
        p.feed("==> translate")
        p.feed("FAILED: translate (log /root/mkwmp-build/translate.log)")
        self.assertEqual((p.failed_step, p.failed_log), ("translate", "/root/mkwmp-build/translate.log"))

    def test_unknown_lines(self):
        p = b.BuildProgress()
        p.feed("==> something new")
        p.feed("random output")
        self.assertIsNone(p.step)

    def test_version_names(self):
        self.assertEqual(b.version_name("180"), "1.8.0")
        self.assertEqual(b.version_name("1.9.0"), "1.9.0")

    def test_monotonic(self):
        fractions = []
        for name, _w in b.BUILD_STEPS:
            p = b.BuildProgress()
            p.feed(f"==> {name}")
            fractions.append(p.fraction())
        self.assertEqual(fractions, sorted(fractions))


class Planning(unittest.TestCase):
    def test_plan(self):
        self.assertEqual(b.plan_upload(100, None, True, False), ("fresh", 0))
        self.assertEqual(b.plan_upload(100, 100, True, False), ("skip", 100))
        self.assertEqual(b.plan_upload(100, 40, True, False), ("resume", 40))
        self.assertEqual(b.plan_upload(100, 140, True, False), ("conflict", 0))
        self.assertEqual(b.plan_upload(100, 140, True, True), ("fresh", 0))
        # a package that is not the one we uploaded: replaced, even at the same size
        self.assertEqual(b.plan_upload(100, 100, False, True), ("fresh", 0))
        self.assertEqual(b.plan_upload(100, 40, False, True), ("fresh", 0))

    def test_nup_conflicts(self):
        entries = [("mine.nup", 50, False), ("old.NUP", 90, False), ("backup", None, True),
                   ("mkwmp.ini", 3, False)]
        self.assertEqual(b.nup_conflicts(entries, "mine.nup", 100), ["old.NUP"])
        self.assertEqual(b.nup_conflicts([("mine.nup", 200, False)], "mine.nup", 100), ["mine.nup"])

    def test_format(self):
        self.assertEqual(b.fmt_size(1536), "1.5 KB")
        self.assertEqual(b.fmt_duration(3725), "1:02:05")
        self.assertEqual(b.fmt_duration(65), "1:05")
        m = b.RateMeter()
        m.add(0, 0.0)
        m.add(10_000_000, 1.0)
        self.assertAlmostEqual(m.speed(), 10_000_000)


class Ps5Listing(unittest.TestCase):
    """The PS5's ftpsrv lists the current folder whatever MLSD's path says: the .nup in mkwmp/ must still be seen."""

    def test_listdir_inside_the_folder(self):
        data = "/data/homebrew/PPSA99180/mkwmp"
        for mlsd in (True, False):
            fake = FakeFtp(files={f"{data}/Mario Kart World.nup": b"x" * 7, "/data/homebrew/PPSA99180/eboot.bin": b"e"},
                           dirs={"/data", "/data/homebrew", "/data/homebrew/PPSA99180", data, data + "/logs"}, mlsd=mlsd)
            entries = b.Ps5Ftp(fake).listdir(data)
            self.assertIn(("Mario Kart World.nup", 7, False), entries, mlsd)
            self.assertIn(("logs", None, True), entries, mlsd)
            self.assertEqual(fake.cur, "/", "the listing leaves the current folder at /")
        self.assertIsNone(b.Ps5Ftp(FakeFtp()).listdir("/nowhere"))

    def test_same_game_under_another_name(self):
        entries = [("Mario Kart World.nup", 23541004803, False), ("old.nup", 23365053535, False), ("logs", None, True)]
        self.assertEqual(b.same_size_nup(entries, 23541004803), "Mario Kart World.nup")
        self.assertIsNone(b.same_size_nup(entries, 1))
        # the one kept is not a conflict; the other .nup is
        self.assertEqual(b.nup_conflicts(entries, "Mario Kart World.nup", 23541004803), ["old.nup"])

    def test_parse_list_lines(self):
        lines = ["drwxrwxrwx 2 0 0 65536 Dec 03 17:42 .", "drwxrwxrwx 2 0 0 65536 Dec 03 17:42 ..",
                 "-rwxrwxrwx 1 0 0 23541004803 Dec 03 16:15 Mario Kart World.nup",
                 "drwxrwxrwx 2 0 0 65536 Dec 03 16:36 backup-1.8.0", "total 12"]
        self.assertEqual(b.parse_list_lines(lines),
                         [("Mario Kart World.nup", 23541004803, False), ("backup-1.8.0", None, True)])


class Ftp(unittest.TestCase):
    def setUp(self):
        fd, self.local = tempfile.mkstemp()
        self.data = os.urandom(3 * 1024 + 17)
        with os.fdopen(fd, "wb") as f:
            f.write(self.data)

    def tearDown(self):
        os.remove(self.local)

    def upload(self, ftp, offset, cancel=None, **kw):
        seen = []
        ftp.upload(self.local, "/d/f.nup", offset, seen.append, cancel or threading.Event(), blocksize=1024, **kw)
        return seen

    def test_fresh_and_resume(self):
        fake = FakeFtp(dirs={"/d"})
        ftp = b.Ps5Ftp(fake)
        self.assertIsNone(ftp.size("/d/f.nup"))
        seen = self.upload(ftp, 0)
        self.assertEqual(bytes(fake.files["/d/f.nup"]), self.data)
        self.assertEqual(seen[-1], len(self.data))
        # cut it, then resume from what is there: the result is the whole file again
        del fake.files["/d/f.nup"][1500:]
        plan, off = b.plan_upload(len(self.data), ftp.size("/d/f.nup"), True, False)
        self.assertEqual((plan, off), ("resume", 1500))
        self.upload(ftp, off)
        self.assertEqual(bytes(fake.files["/d/f.nup"]), self.data)
        self.assertIn("STOR /d/f.nup REST 1500", fake.commands)

    def test_resume_without_rest(self):
        fake = FakeFtp(files={"/d/f.nup": self.data[:2000]}, dirs={"/d"}, rest=False)
        self.upload(b.Ps5Ftp(fake), 2000)
        self.assertEqual(bytes(fake.files["/d/f.nup"]), self.data)
        self.assertIn("APPE /d/f.nup", fake.commands)

    def test_cancel_keeps_part(self):
        fake = FakeFtp(dirs={"/d"})
        cancel = threading.Event()
        ftp = b.Ps5Ftp(fake)

        def stop_after_two(sent):
            if sent >= 2048:
                cancel.set()
        with self.assertRaises(b.Cancelled):
            ftp.upload(self.local, "/d/f.nup", 0, stop_after_two, cancel, blocksize=1024)
        self.assertEqual(len(fake.files["/d/f.nup"]), 2048)
        self.upload(ftp, ftp.size("/d/f.nup"))
        self.assertEqual(bytes(fake.files["/d/f.nup"]), self.data)

    def test_listing_and_dirs(self):
        for mlsd in (True, False):
            fake = FakeFtp(files={"/h/P/mkwmp/a.nup": b"x", "/h/P/eboot.bin": b"e"},
                           dirs={"/h", "/h/P", "/h/P/mkwmp", "/h/P/sce_sys"}, mlsd=mlsd)
            ftp = b.Ps5Ftp(fake)
            self.assertEqual(sorted(ftp.listdir("/h/P")), [("eboot.bin", 1, False), ("mkwmp", None, True),
                                                           ("sce_sys", None, True)])
            self.assertIsNone(ftp.listdir("/nope"))
            ftp.makedirs("/h/P/mkwmp/backup")
            self.assertTrue(ftp.isdir("/h/P/mkwmp/backup"))
            ftp.rename("/h/P/mkwmp/a.nup", "/h/P/mkwmp/backup/a.nup")
            self.assertTrue(ftp.exists("/h/P/mkwmp/backup/a.nup"))
            self.assertFalse(ftp.exists("/h/P/mkwmp/a.nup"))
            self.assertIsNone(ftp.free_space("/h"))     # AVBL unknown: no number, no error


if __name__ == "__main__":
    unittest.main()
