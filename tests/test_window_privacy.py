import ctypes
from ctypes import wintypes
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import window_privacy


class WindowPrivacyTests(unittest.TestCase):
    def test_non_windows_returns_false(self):
        with patch.object(window_privacy.sys, 'platform', 'darwin'):
            self.assertFalse(window_privacy.exclude_from_capture(123, True))
            self.assertEqual(window_privacy.top_level_handle(123), 0)

    def test_windows_calls_display_affinity_with_exclude_flag(self):
        user32 = MagicMock()
        user32.SetWindowDisplayAffinity.return_value = 1
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', return_value=user32):
            self.assertTrue(window_privacy.exclude_from_capture(123, True))
            self.assertTrue(window_privacy.exclude_from_capture(123, False))
        user32.SetWindowDisplayAffinity.assert_any_call(123, 0x11)
        user32.SetWindowDisplayAffinity.assert_any_call(123, 0)
        self.assertEqual(user32.SetWindowDisplayAffinity.argtypes, [wintypes.HWND, wintypes.DWORD])
        self.assertIs(user32.SetWindowDisplayAffinity.restype, wintypes.BOOL)

    def test_api_failure_returns_false(self):
        user32 = MagicMock()
        user32.SetWindowDisplayAffinity.return_value = 0
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', return_value=user32):
            self.assertFalse(window_privacy.exclude_from_capture(123, True))

    def test_missing_api_returns_false(self):
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', side_effect=AttributeError):
            self.assertFalse(window_privacy.exclude_from_capture(123, True))
            self.assertEqual(window_privacy.top_level_handle(123), 0)

    def test_top_level_handle_prefers_get_ancestor_with_64bit_handle_and_types(self):
        user32 = MagicMock()
        high_bit_hwnd = 0x80000001
        root_hwnd = 0x1_0000_0042
        user32.GetAncestor.return_value = root_hwnd
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', return_value=user32):
            self.assertEqual(window_privacy.top_level_handle(high_bit_hwnd), root_hwnd)
        user32.GetAncestor.assert_called_once_with(high_bit_hwnd, window_privacy.GA_ROOT)
        self.assertEqual(user32.GetAncestor.argtypes, [wintypes.HWND, wintypes.UINT])
        self.assertIs(user32.GetAncestor.restype, wintypes.HWND)
        user32.GetParent.assert_not_called()

    def test_top_level_handle_falls_back_to_get_parent(self):
        fallback_only = SimpleNamespace(GetParent=MagicMock(return_value=456))
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', return_value=fallback_only):
            self.assertEqual(window_privacy.top_level_handle(123), 456)
        fallback_only.GetParent.assert_called_once_with(123)
        self.assertEqual(fallback_only.GetParent.argtypes, [wintypes.HWND])
        self.assertIs(fallback_only.GetParent.restype, wintypes.HWND)

        zero_ancestor = MagicMock()
        zero_ancestor.GetAncestor.return_value = 0
        zero_ancestor.GetParent.return_value = 789
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32', return_value=zero_ancestor):
            self.assertEqual(window_privacy.top_level_handle(123), 789)
        zero_ancestor.GetParent.assert_called_once_with(123)

    def test_zero_and_invalid_handles_are_guarded_without_api_call(self):
        with patch.object(window_privacy.sys, 'platform', 'win32'), \
             patch.object(window_privacy, '_user32') as user32_mock:
            for bad in (0, None, -1, False, 'not-an-int'):
                self.assertEqual(window_privacy.top_level_handle(bad), 0)
                self.assertFalse(window_privacy.exclude_from_capture(bad, True))
        user32_mock.assert_not_called()

    def test_ctypes_argument_and_overflow_errors_return_safe_defaults(self):
        for exc in (ctypes.ArgumentError('bad arg'), OverflowError('too big'), ValueError('bad'), OSError('fail')):
            with self.subTest(exc=type(exc).__name__):
                user32 = MagicMock()
                user32.GetAncestor.side_effect = exc
                user32.GetParent.side_effect = exc
                user32.SetWindowDisplayAffinity.side_effect = exc
                with patch.object(window_privacy.sys, 'platform', 'win32'), \
                     patch.object(window_privacy, '_user32', return_value=user32):
                    self.assertEqual(window_privacy.top_level_handle(123), 0)
                    self.assertFalse(window_privacy.exclude_from_capture(123, True))


if __name__ == '__main__':
    unittest.main()
