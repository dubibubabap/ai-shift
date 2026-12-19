from pathlib import Path
import tempfile
import unittest

from aishift.desktop_install import stage


class InstallTests(unittest.TestCase):
    def test_only_ship_application_code(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            src=root/"source"
            target=root/"program"
            (src/"aishift"/"ui").mkdir(parents=True)
            for p in ("Desktop.pyw","aishift/__init__.py","aishift/desktop_host.py","aishift/ui/app.js",
                      "aishift/test.sqlite","aishift/.env","connections.json","private.key","Start-Desktop.cmd"):
                (src/p).write_text("example",encoding="utf-8")
            stage(src,target)
            self.assertEqual({p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()},
                             {"Desktop.pyw","aishift/__init__.py","aishift/desktop_host.py","aishift/ui/app.js","Start-Desktop.cmd"})
            (target/"my-notes").write_text("preserve",encoding="utf-8")
            stage(src,target)
            self.assertEqual((target/"my-notes").read_text(),"preserve")
