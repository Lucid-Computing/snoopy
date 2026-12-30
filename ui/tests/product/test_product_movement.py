"""The movement rules, read from the real pages of both organisations: what kind of link leads
where. A link says by its shape where it goes, so a rule here is a pair: the
shape, and the place it may lead to."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

import pytest
from pages_html import Node, parse
from test_product_addresses import PAGES

TOP = {"/": "Home", "/plans": "Plans", "/plan-runs": "Runs", "/data": "Data"}
TOP |= {"/activity": "Activity", "/how-it-works": "How it works", "/settings": "Settings"}
PLAN = "Subscription use"
CRUMBS = [  # what an address ends with, its breadcrumb, and where the plan's crumb leads
    (r"/connect", ["Plans", "Connect a repository"], None),
    (r"/plans/[^/]+(/versions|/runs|/settings)?", ["Plans", PLAN], None),
    (r"/plans/[^/]+/versions/(\d+)(/code|/discussion)?", ["Plans", PLAN, "Version {}"], "versions"),
    (r"/plans/[^/]+/commits/(\w{7})\w{33}", ["Plans", PLAN, "Commit {}"], "versions"),
    (r"/plans/[^/]+/runs/new", ["Plans", PLAN, "New run"], "runs"),
    (r"/plans/[^/]+/runs/(\d+)", ["Plans", PLAN, "Run {}"], "runs"),
]
TABS = {"Plan": "", "Reviews": "/versions", "Runs": "/runs", "Settings": "/settings"}
TABS |= {"Changes": "", "Discussion": "/discussion"}
TAB_ICONS = {"Plan": "i-plans", "Reviews": "i-pull", "Runs": "i-runs", "Settings": "i-settings"}
TAB_ICONS |= {"Changes": "i-changes", "Discussion": "i-comment"}
OPENS_A_PAGE = {  # the buttons that act nowhere yet: their label is the page's title
    "New run": r"/plans/[^/]+/runs/new",
    "New run on the same period": r"/plans/[^/]+/runs/new",
    "Connect a repository": r"/connect",
    "Cancel": r"/plans(/[^/]+/runs)?",
}


@pytest.fixture
def shown(journey, example):
    """Each page as each organisation sees it, by its address: version 1 agreed and run, a
    commit that did not build, version 2 with a request for changes, and version 3."""
    j = journey.connect().agree(1)
    j.run()
    j.push(2)
    j.review(2, ("plan.yaml", 3, "Say what a session is."))
    assert j.finish(2, "changes", "Count the unsure sessions apart.").status_code == 303
    plan = example[2]["plan.yaml"].replace("steps/sessions.py", "steps/none.py")
    assert j.push({"plan.yaml": plan}) == "check-failed"
    bad = j.repo.head
    j.push(3)
    pages = {}
    more = [("{plan}/versions/1", "both"), ("{plan}/versions/3", "both")]
    for address, *_, who in [*PAGES, *more]:
        if address.startswith("/help/"):  # a part, for the side panel
            continue
        here = address.format(plan=j.plan, bad=bad, run="")
        for party, browser in (("lab", j.lab), ("auditor", j.auditor)):
            if who in ("both", party):
                answer = browser.get(here)
                assert answer.status_code == 200, (party, here)
                pages[party, here] = parse(answer.text)
    return pages


def object_of(path: str) -> str:
    """The object a page belongs to: its address without its tab."""
    path = re.sub(r"(/versions/\d+)/(code|discussion)$|(/runs/\d+)/how-it-ran$", r"\1\3", path)
    return re.sub(r"^(/plans/[^/]+)/(versions|runs|settings)$", r"\1", path)


def crumbs_of(page: Node) -> list[Node]:
    found = page.all("nav", cls="crumbs")
    return found[0].all("li") if found else []


def icons(node: Node) -> set[str]:
    return {(use.attrs.get("href") or "").partition("#")[2] for use in node.all("use")}


def test_the_breadcrumb_of_every_page(shown):
    for (party, here), page in shown.items():
        path = urlsplit(here).path
        crumbs = crumbs_of(page)
        lit = [item for item in page.all("a", cls="nav-item") if "aria-current" in item.attrs]
        assert len(lit) == 1, (party, here)
        if path in TOP:
            assert crumbs == [], here
            assert lit[0].attrs["href"] == path
            if path != "/":  # Home's title is what needs you
                assert page.one("h1").text == TOP[path]
            continue
        found = [(names, tab, re.fullmatch(form, path)) for form, names, tab in CRUMBS]
        (names, tab, match) = next(one for one in found if one[2])
        number = match.groups()[0] if match.groups() else ""
        assert [crumb.text for crumb in crumbs] == [name.format(number) for name in names], here
        assert lit[0].attrs["href"] == "/plans"
        links = [crumb.all("a") for crumb in crumbs]
        assert not links.pop() and all(len(one) == 1 for one in links), here
        assert links[0][0].attrs["href"] == "/plans"
        if tab:
            plan = "/".join(path.split("/")[:3])
            assert links[1][0].attrs["href"] == f"{plan}/{tab}"


def test_a_tab_stays_in_its_object(shown):
    seen = set()
    for (party, here), page in shown.items():
        path = urlsplit(here).path
        bars = page.all("nav", cls="tabs")
        assert len(bars) <= 1
        for bar in bars:
            tabs = bar.all("a", cls="tab")
            for tab in tabs:
                name = tab.text.partition(",")[0]
                assert urlsplit(tab.attrs["href"]).path == object_of(path) + TABS[name], here
                # A noun behind its own icon, the same everywhere: never an arrow, which would
                # say that it leaves the object.
                assert icons(tab) == {TAB_ICONS[name]}, here
                assert [svg.attrs.get("aria-hidden") for svg in tab.all("svg")] == ["true"]
                seen.add(name)
            (current,) = [tab for tab in tabs if "aria-current" in tab.attrs]
            assert urlsplit(current.attrs["href"]).path == path
            if re.fullmatch(r"/plans/[^/]+", object_of(path)):
                assert ("Settings" in bar.text) == (party == "lab"), here
    assert seen == set(TABS)


def test_the_tabs_of_an_object_share_all_that_is_above_them(shown):
    """The breadcrumb, the title and the tab bar's names are those of the object."""
    above = {}
    for (party, here), page in shown.items():
        if page.all("nav", cls="tabs"):
            told = (
                [crumb.text for crumb in crumbs_of(page)],
                page.one("h1").text,
                [tab.text for tab in page.all("a", cls="tab")],
            )
            key = party, object_of(urlsplit(here).path)
            assert above.setdefault(key, told) == told, here
    assert len(above) > 6


def test_a_link_to_another_object_looks_like_one(shown):
    """What leaves the object of the page is a line of a table, a name with an arrow, a help
    link, a download, or one of the buttons that open a page. Only the main button of a page
    has an arrow too: it opens the page where the act is done."""
    kinds = set()
    names = {
        urlsplit(here).path: (crumbs_of(page) or [page.one("h1")])[-1].text
        for (_, here), page in shown.items()
    }
    for (party, here), page in shown.items():
        path = urlsplit(here).path
        for link in page.one("main").all("a"):
            crumb = any(link in nav.all("a") for nav in page.all("nav", cls="crumbs"))
            href = link.attrs["href"]
            to = urlsplit(urljoin(f"http://here{here}", href))
            assert to.netloc == "here" and "target" not in link.attrs, "it leaves the server"
            if crumb or object_of(to.path) == object_of(path):
                assert "i-chevron-right" not in icons(link), (here, href, "goes nowhere deeper")
                continue
            told = (party, here, href, link.text)
            marks, classes = icons(link), set(link.classes)
            if classes & {"obj", "obj-block", "go"}:
                # "obj-block" on a button: the first thing that needs you, on Home. Its button
                # is the way to that object, and is named as any other link to it.
                if "obj" not in classes and "go" not in classes:
                    assert here == "/" and classes == {"btn", "btn-primary", "obj-block"}, told
                kinds.add("way out" if "go" in classes else "object")
                assert "i-arrow-right" in marks and "i-chevron-right" not in marks, told
                if "go" not in classes and to.path in names:
                    name, _, tab = link.text.partition(", ")
                    assert not tab or to.path.endswith(TABS[tab]), told
                    is_settings = name == f"Settings of {PLAN}" and to.path.endswith("/settings")
                    assert name == names[to.path] or is_settings, told
            elif "data-run" in classes:
                # On Data, a run that read the month: the whole line is the link, with the
                # arrow of a link to another object, and it starts with that object's name.
                kinds.add("object")
                assert "i-arrow-right" in marks and "i-chevron-right" not in marks, told
                assert path == "/data", told
                assert link.one("strong").text == names[to.path], told
            elif "table-link" in classes:
                # A line of a table: the whole line is the link. From a list to one of its
                # things, or one level deeper.
                kinds.add("child")
                assert not marks & {"i-arrow-right", "i-chevron-right"}, told
                assert "/" in to.path.strip("/"), told
                assert path in TOP or to.path.startswith(object_of(path) + "/"), told
            elif classes & {"help", "info"}:  # the term itself, or the information icon
                kinds.add("help")
                assert to.path == "/how-it-works" and to.fragment, told
                assert marks & {"i-help", "i-info"}, told
            elif "i-download" in marks:
                kinds.add("download")
                assert re.search(r"(\.json|/signature)$", to.path) and "Download" in link.text, told
            else:
                kinds.add("button")
                assert "btn" in classes and "i-chevron-right" not in marks, told
                assert ("i-arrow-right" in marks) == ("btn-primary" in classes), told
                assert re.fullmatch(OPENS_A_PAGE[link.text], to.path), told
    assert kinds >= {"child", "object", "way out", "help", "button"}


def test_only_home_has_the_ways_to_the_lists(shown):
    """From the content to a page of the sidebar, on Home and nowhere else."""
    for (_, here), page in shown.items():
        for link in page.one("main").all("a"):
            if link.text.startswith("All ") and "go" in link.classes:
                assert here == "/", here
                assert link.text == f"All {TOP[link.attrs['href']].lower()}"


def test_every_link_of_every_page_opens(shown, journey):
    """No link leads nowhere, for the person who sees it. Files and old pages included."""
    browsers = {"lab": journey.lab, "auditor": journey.auditor}
    opened = {}
    for (party, here), page in shown.items():
        for link in page.all("a"):
            to = urlsplit(urljoin(f"http://here{here}", link.attrs["href"]))
            address = to.path + (f"?{to.query}" if to.query else "")
            if (party, address) not in opened:
                answer = browsers[party].get(address)
                assert answer.status_code == 200, (party, here, address)
                html = answer.headers["content-type"].startswith("text/html")
                opened[party, address] = parse(answer.text) if html else None
            target = opened[party, address]
            if to.fragment and target is not None:
                ids = {node.attrs["id"] for node in target.has("id")}
                assert to.fragment in ids, (party, here, link.attrs["href"])
