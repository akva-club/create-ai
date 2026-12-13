"""Check the guest board against the running frontend without submitting a source."""

import argparse

from playwright.sync_api import Browser, Page, expect, sync_playwright


def watch_connectors(page: Page) -> None:
    """Report a page error if the board curves move with the zooming deck."""
    page.wait_for_function(
        "() => document.querySelectorAll('.bcard').length === 5 && "
        "[...document.querySelectorAll('.bcard')].every(card => !card.getAnimations().length)"
    )
    page.locator(".links").evaluate(
        """svg => {
            const paths = [...svg.querySelectorAll('path')]
            const initial = paths.map(path => path.getBoundingClientRect())
            const sample = () => {
                if (!svg.isConnected) return
                paths.forEach((path, i) => {
                    const box = path.getBoundingClientRect()
                    for (const edge of ['left', 'top', 'right', 'bottom']) {
                        if (Math.abs(box[edge] - initial[i][edge]) > 0.5)
                            throw new Error('Board connector moved during navigation')
                    }
                })
                requestAnimationFrame(sample)
            }
            sample()
        }"""
    )


def check_preview(browser: Browser, url: str, compact: bool) -> None:
    """Open each guide, return through board history and focus the original link input."""
    page = browser.new_page(
        viewport={"width": 320, "height": 568} if compact else {"width": 1440, "height": 900},
        reduced_motion="reduce" if compact else "no-preference",
    )
    errors: list[Exception] = []
    page.on("pageerror", errors.append)
    page.set_default_timeout(10000)
    try:
        page.goto(url, wait_until="domcontentloaded")
        page.get_by_role("button", name="skip the brief").click()
        cards = page.locator(".bcard")
        expect(cards).to_have_count(5)
        if compact:
            expect(page.locator(".preview-intro")).to_be_in_viewport()
        else:
            expect(page.locator(".links path")).to_have_count(5)
            watch_connectors(page)
        reasons: set[str] = set()
        for index, card in enumerate(cards.all()):
            card.click()
            page.wait_for_selector("body.page-over")
            guide = page.get_by_role("region", name="Quick guide")
            expect(guide.get_by_role("listitem")).to_have_count(3)
            expect(page.locator(".page .tiles")).to_have_count(0)
            reasons.add(guide.locator("p").inner_text())
            if index == 4:
                guide.get_by_role("button", name="Add a link").click()
            else:
                page.get_by_role("button", name="Board", exact=True).click()
            page.wait_for_selector("body:not(.flying)")
        assert len(reasons) == 5, "Every preview needs its own explanation."
        link = page.get_by_role("textbox", name="Project link")
        expect(link).to_be_focused()
        expect(link).to_be_in_viewport()
        assert not errors, errors
    finally:
        page.close()


def main() -> None:
    """Run the wide animation and compact reduced-motion checks in fresh guest sessions."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5173/")
    parser.add_argument("--channel", help="Installed Chromium channel, such as chrome")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, chromium_sandbox=True)
        try:
            check_preview(browser, args.url, compact=False)
            check_preview(browser, args.url, compact=True)
        finally:
            browser.close()
    print("Board preview passed.")


if __name__ == "__main__":
    main()
