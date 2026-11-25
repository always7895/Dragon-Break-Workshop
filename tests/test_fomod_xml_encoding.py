import tempfile
import unittest
from pathlib import Path
from fixture import modops

BODY = '<config><moduleName>Caf\u00e9 \u4e2d\u6587</moduleName></config>'


class FomodXmlEncoding(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ModuleConfig.xml"
            path.write_bytes(data)
            return modops.read_fomod_xml(path)

    def name(self, data):
        return self.read(data).find("moduleName").text

    def test_utf8_bytes_with_utf16_declaration(self):
        data = ('<?xml version="1.0" encoding="UTF-16"?>' + BODY).encode("utf-8")
        self.assertEqual(self.name(data), "Caf\u00e9 \u4e2d\u6587")

    def test_utf16_bom_with_utf8_declaration(self):
        text = '<?xml version="1.0" encoding="utf-8"?>' + BODY
        self.assertEqual(self.name(text.encode("utf-16")), "Caf\u00e9 \u4e2d\u6587")

    def test_utf16_without_bom(self):
        text = '<?xml version="1.0" encoding="UTF-8"?>' + BODY
        self.assertEqual(self.name(text.encode("utf-16-le")), "Caf\u00e9 \u4e2d\u6587")
        self.assertEqual(self.name(text.encode("utf-16-be")), "Caf\u00e9 \u4e2d\u6587")

    def test_utf8_bom(self):
        data = b"\xef\xbb\xbf" + ('<?xml version="1.0" encoding="utf-16"?>' + BODY).encode("utf-8")
        self.assertEqual(self.name(data), "Caf\u00e9 \u4e2d\u6587")

    def test_legacy_single_byte(self):
        data = '<?xml version="1.0" encoding="windows-1252"?><config><moduleName>Caf\u00e9</moduleName></config>'.encode("cp1252")
        self.assertEqual(self.name(data), "Caf\u00e9")
        data = '<config><moduleName>Caf\u00e9</moduleName></config>'.encode("cp1252")
        self.assertEqual(self.name(data), "Caf\u00e9")

    def test_no_declaration(self):
        self.assertEqual(self.name(BODY.encode("utf-8")), "Caf\u00e9 \u4e2d\u6587")

    def test_malformed_still_fails_closed(self):
        for data in (b'<?xml version="1.0" encoding="UTF-16"?><config><a></config>',
                     b"", "<config>\u00e9".encode("utf-16"), b"\xff\xfe\x00"):
            with self.assertRaises(modops.ModopsError):
                self.read(data)

    def test_entity_not_expanded(self):
        data = (b'<?xml version="1.0"?><!DOCTYPE c [<!ENTITY x SYSTEM "file:///C:/Windows/win.ini">]>'
                b'<config><moduleName>&x;</moduleName></config>')
        with self.assertRaises(modops.ModopsError):
            self.read(data)


if __name__ == "__main__":
    unittest.main()
