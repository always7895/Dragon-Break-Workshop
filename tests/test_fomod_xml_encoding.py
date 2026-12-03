import tempfile
import unittest
from pathlib import Path
from fixture import modops

BODY = '<config><moduleName>Caf\u00e9 \u4e2d\u6587</moduleName></config>'

class FomodXmlEncoding(unittest.TestCase):
    def test_encodings_boms_malformed_and_entity_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ModuleConfig.xml"
            read = lambda d: path.write_bytes(d) and modops.read_fomod_xml(path)
            name = lambda d: (path.write_bytes(d), modops.read_fomod_xml(path).find("moduleName").text)[1]
            for raw in (('<?xml version="1.0" encoding="UTF-16"?>' + BODY).encode("utf-8"),
                        ('<?xml version="1.0" encoding="utf-8"?>' + BODY).encode("utf-16"),
                        ('<?xml version="1.0" encoding="UTF-8"?>' + BODY).encode("utf-16-le"),
                        ('<?xml version="1.0" encoding="UTF-8"?>' + BODY).encode("utf-16-be"),
                        b"\xef\xbb\xbf" + ('<?xml version="1.0" encoding="utf-16"?>' + BODY).encode("utf-8"),
                        BODY.encode("utf-8")):
                self.assertEqual("Caf\u00e9 \u4e2d\u6587", name(raw))
            for raw in ('<?xml version="1.0" encoding="windows-1252"?><config><moduleName>Caf\u00e9</moduleName></config>'.encode("cp1252"),
                        '<config><moduleName>Caf\u00e9</moduleName></config>'.encode("cp1252")):
                self.assertEqual("Caf\u00e9", name(raw))
            for bad in (b'<?xml version="1.0" encoding="UTF-16"?><config><a></config>', b"", "<config>\u00e9".encode("utf-16"), b"\xff\xfe\x00",
                        b'<?xml version="1.0"?><!DOCTYPE c [<!ENTITY x SYSTEM "file:///C:/Windows/win.ini">]><config><moduleName>&x;</moduleName></config>'):
                with self.assertRaises(modops.ModopsError):
                    path.write_bytes(bad)
                    modops.read_fomod_xml(path)

if __name__ == "__main__":
    unittest.main()
