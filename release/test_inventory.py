from types import SimpleNamespace
import unittest
from unittest.mock import patch
from release.inventory import ready


def page(text, token=""):
    return SimpleNamespace(stdout=text,stderr=("Next page token: "+token+"\n") if token else "")


class Listing(unittest.TestCase):
    @patch("release.inventory.subprocess.run")
    def test_next_page(self, run):
        run.side_effect=[page("oc-old  time  Stopped\nother  time  Ready\n","continue"),
                         page("oc-new  time  Ready\n")]
        self.assertEqual(ready(), {"oc-new"})
        self.assertEqual(run.call_args.args[0][-2:], ["--page-token","continue"])

    @patch("release.inventory.subprocess.run")
    def test_repeat(self, run):
        run.return_value=page("","loop")
        with self.assertRaises(ValueError):
            ready()
