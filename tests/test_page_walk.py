import unittest

from computer_service import ui


class Fake:
    def __init__(self, kind, name="", kids=()):
        self.ControlTypeName, self.Name, self.kids = kind, name, list(kids)

    def GetChildren(self):
        return self.kids


def chain(depth, leaf):
    node = leaf
    for _ in range(depth):
        node = Fake("PaneControl", "", [node])
    return node


def browser(layers_above_page):
    toolbar = Fake("PaneControl", "toolbar", [Fake("ButtonControl", "Reload")])
    page = Fake("DocumentControl", "GitHub", [chain(6, Fake("HyperlinkControl", "Pull requests"))])
    return Fake("WindowControl", "Chrome", [toolbar, chain(layers_above_page, page)])


class PageWalk(unittest.TestCase):
    def names(self, root):
        return [c.Name for _, c in ui.walk_page(root, 9, 900)]

    def test_plain_walk_cannot_reach_a_deep_page(self):
        root = browser(8)
        self.assertNotIn("Pull requests", [c.Name for _, c in ui.walk(root, 9, 900)])

    def test_page_controls_are_found_in_a_browser(self):
        for layers in (3, 8, 12):
            names = self.names(browser(layers))
            self.assertIn("Pull requests", names, layers)
            self.assertIn("Reload", names)

    def test_page_controls_are_listed_once(self):
        names = self.names(browser(2))
        self.assertEqual(names.count("Pull requests"), 1)
        self.assertEqual(names.count("GitHub"), 1)

    def test_a_window_without_a_page_walks_as_before(self):
        root = Fake("WindowControl", "Notepad", [Fake("ButtonControl", "Save")])
        self.assertEqual(self.names(root), ["Save"])

    def test_a_huge_page_is_capped(self):
        page = Fake("DocumentControl", "big", [Fake("ButtonControl", f"b{i}") for i in range(10000)])
        root = Fake("WindowControl", "Chrome", [page])
        self.assertLessEqual(len(ui.walk_page(root, 9, 900, page_items=2500)), 2503)


if __name__ == "__main__":
    unittest.main()
