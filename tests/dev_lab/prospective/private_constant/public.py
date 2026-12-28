import unittest

from route_source import prepare


class PrivateDefault(unittest.TestCase):
    def test_private_default(self):
        text = "_DEFAULT = 33\n\n\ndef check_status():\n    return _DEFAULT\n"
        for policy in ("symbol", "auto"):
            request = {"goal": "What does check_status() return?", "files": {"app.py": text}}
            self.assertEqual(prepare(request, policy)["ranges"]["app.py"], [(1, 1), (4, 5)])


if __name__ == "__main__":
    unittest.main()
