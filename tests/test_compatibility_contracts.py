"""Compatibility witnesses for type/lint modernization at public boundaries."""

import unittest

from catlabel.protocol.family import ProtocolCommandSet, ProtocolFamily
from catlabel.protocol.steps import ProtocolReplyExpectation, ProtocolStepOperation
from catlabel.protocol.types import ImageEncoding, PaperMode
from catlabel.raster import PixelFormat
from catlabel.transport.bluetooth.types import DeviceTransport


class CompatibilityContracts(unittest.TestCase):
    def test_modern_string_enums_preserve_legacy_formatting(self) -> None:
        for enum_class in (
            ProtocolFamily,
            ProtocolCommandSet,
            ProtocolStepOperation,
            ProtocolReplyExpectation,
            ImageEncoding,
            PaperMode,
            PixelFormat,
            DeviceTransport,
        ):
            for value in enum_class:
                expected = f"{enum_class.__name__}.{value.name}"
                with self.subTest(enum=enum_class.__name__, member=value.name):
                    self.assertEqual(str(value), expected)
                    self.assertEqual(f"{value}", expected)
                    for spec in ("", ">28", "^32", ".10"):
                        self.assertEqual(format(value, spec), format(expected, spec))
