import unittest
from unittest.mock import Mock

from papouch import Quido, QuidoInfo


class QuidoInfoTest(unittest.TestCase):

    def test_parse_name_with_asymmetric_counts_and_model_suffix(self):
        payload = 'Quido ETH 3/0B; v0254.03.35; f66 97'
        self.assertEqual(QuidoInfo.from_raw_name_and_version(payload), QuidoInfo(
            name='Quido ETH 3/0B', inputs=3, outputs=0, version='v0254.03.35', raw=payload))

    def test_direct_construction_does_not_require_version_or_raw(self):
        info = QuidoInfo(name='Quido ETH 3/0B', inputs=3, outputs=0)
        self.assertIsNone(info.version)
        self.assertIsNone(info.raw)

    def test_missing_version_is_allowed(self):
        for suffix in ('', '; ', '; f66 97; t1'):
            with self.subTest(suffix=suffix):
                payload = 'Quido ETH 3/0B' + suffix
                self.assertEqual(QuidoInfo.from_raw_name_and_version(payload), QuidoInfo(
                    name='Quido ETH 3/0B', inputs=3, outputs=0, raw=payload))

    def test_missing_counts_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Missing input/output counts'):
            QuidoInfo.from_raw_name_and_version('Quido ETH; v0254.03.35')

    def test_sync_get_info_with_or_without_frame_terminator(self):
        payload = ' Quido USB 4/4 ;  v0253.03.35;f66 97; t1 '
        for terminator in (b'', b'\r'):
            with self.subTest(terminator=terminator):
                quido = Quido()
                quido.cmd = Mock(return_value=b'*B10' + payload.encode() + terminator)
                self.assertEqual(quido.get_info(), QuidoInfo(
                    name='Quido USB 4/4', inputs=4, outputs=4, version='v0253.03.35', raw=payload))
                quido.cmd.assert_called_once_with(b'?')

    def test_get_name_preserves_legacy_list(self):
        quido = Quido()
        quido.cmd = Mock(return_value=b'*B10Quido USB 4/4; v0253.03.35; t1\r')
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(quido.get_name(), ['Quido USB 4/4', 'v0253.03.35', 't1'])
