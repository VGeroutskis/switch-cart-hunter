from switch_watch import watcher
from switch_watch.stores import search


class FakePage:
    def __init__(self, title, resolves=True):
        self._title = title
        self.resolves = resolves
        self.waits = []

    def title(self):
        return self._title

    def wait_for_function(self, expression, timeout):
        self.waits.append(timeout)
        if not self.resolves:
            raise TimeoutError("still on challenge")
        self._title = "Skroutz.gr"


def test_auto_challenge_waits_until_page_loads():
    page = FakePage("Just a moment...")
    assert search.await_auto_challenge(page, "Skroutz") is True
    assert page.waits == [15000]


def test_auto_challenge_gives_up_after_bound():
    page = FakePage("Just a moment...", resolves=False)
    assert search.await_auto_challenge(page, "Skroutz") is False
    assert page.waits == [15000]  # one bounded wait, no retry loop


def test_normal_page_does_not_wait():
    page = FakePage("Super Mario Bros. Wonder - Skroutz.gr")
    assert search.await_auto_challenge(page, "Skroutz") is True
    assert page.waits == []


def test_profile_stores():
    assert watcher.needs_profile("Skroutz")
    assert watcher.needs_profile("Facebook Marketplace")
    assert not watcher.needs_profile("Amazon.de")
    assert not watcher.needs_profile("Vinted")
