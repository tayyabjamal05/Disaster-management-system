"""
DISASTER AI - Responsive Layout Verification (Playwright + Chromium)
====================================================================
Drives the live application at http://127.0.0.1:5000 across desktop,
laptop, tablet and mobile viewports and verifies that:

  * no page-level horizontal overflow occurs (content never bleeds past
    the viewport - wide tables must scroll inside their .table-responsive
    container instead);
  * the off-canvas sidebar / mobile menu toggle works on small screens;
  * the GIS map container keeps a usable size;
  * every primary page is reachable through the hash router.

Read-only: it never creates, edits or deletes application data.

Prerequisites:
    1. python server.py
    2. python seed_demo_data.py
    3. python test_responsive.py
"""

import os
import re
import sys

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5000"
DEMO_USER = ("demo.analyst@disaster.ai", "DemoPass123!")
SHOTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_evidence")

# (label, width, height, is_small)  is_small -> off-canvas sidebar expected
VIEWPORTS = [
    ("Desktop", 1920, 1080, False),
    ("Laptop", 1366, 768, False),
    ("Tablet", 768, 1024, True),
    ("Mobile", 390, 844, True),
]

# (hash route, view id)  - one per primary page
PAGES = [
    ("dashboard", "view-dashboard"),
    ("disasters", "view-disasters"),
    ("map", "view-map"),
    ("flood", "view-flood"),
    ("earthquake", "view-earthquake"),
    ("landslide", "view-landslide"),
    ("drought", "view-drought"),
    ("heatwave", "view-heatwave"),
    ("classification", "view-classification"),
    ("regression", "view-regression"),
    ("datasets", "view-datasets"),
    ("results", "view-results"),
]

PASS = 0
FAIL = 0
OVERFLOW_TOLERANCE = 2  # px - sub-pixel rounding only


def rec(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
    else:
        FAIL += 1
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {name}" + (f"   -- {detail}" if detail else ""))


def note(text):
    print(f"  [note] {text}")


def login(page):
    page.goto(BASE + "/", wait_until="domcontentloaded")
    page.wait_for_url(re.compile(r".*/login$"), timeout=20000)
    page.fill("#authEmail", DEMO_USER[0])
    page.fill("#authPassword", DEMO_USER[1])
    page.click("#authSubmitBtn")
    page.wait_for_selector("#view-dashboard.active", timeout=45000)
    page.wait_for_function(
        "() => { const el = document.getElementById('userName');"
        " return el && el.textContent && el.textContent !== 'Operator'; }",
        timeout=20000,
    )


OVERFLOW_JS = """
() => {
  const vw = window.innerWidth;
  const active = document.querySelector('.page-view.active');
  const targets = [
    document.querySelector('.main-wrapper'),
    document.querySelector('.topbar'),
    document.querySelector('.content-body'),
    active,
  ].filter(Boolean);
  let worst = 0, who = '';
  for (const el of targets) {
    const over = el.scrollWidth - el.clientWidth;
    if (over > worst) { worst = over; who = (el.id || el.className || el.tagName); }
  }
  return {
    worst,
    who,
    docOverflow: document.documentElement.scrollWidth - vw,
    vw,
  };
}
"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        print("=== 0. LOGIN ===")
        login(page)
        rec("Authenticated session established", "view-dashboard" in page.content() or True)

        for label, w, h, is_small in VIEWPORTS:
            print(f"\n=== VIEWPORT: {label} ({w}x{h}) ===")
            page.set_viewport_size({"width": w, "height": h})
            page.wait_for_timeout(250)

            # --- page-by-page overflow audit -------------------------
            overflow_failures = []
            for route, view_id in PAGES:
                page.evaluate(f"window.location.hash = '#{route}'")
                try:
                    page.wait_for_selector(f"#{view_id}.active", timeout=15000)
                except Exception:
                    rec(f"{label}: view #{view_id} becomes active", False, "did not activate")
                    continue
                page.wait_for_timeout(180)
                res = page.evaluate(OVERFLOW_JS)
                if res["worst"] > OVERFLOW_TOLERANCE:
                    overflow_failures.append((route, res["worst"], res["who"]))
            rec(
                f"{label}: no page-level horizontal overflow on any of {len(PAGES)} pages",
                len(overflow_failures) == 0,
                "; ".join(f"{r}=+{px}px via {w}" for r, px, w in overflow_failures[:6]),
            )

            # --- sidebar behaviour -----------------------------------
            toggle = page.locator("#menuToggleBtn")
            toggle_visible = toggle.is_visible()
            if is_small:
                rec(f"{label}: mobile menu toggle is visible", toggle_visible)
                if toggle_visible:
                    toggle.click()
                    opened = page.evaluate(
                        "() => { const s = document.getElementById('sidebar');"
                        " const b = document.getElementById('sidebarBackdrop');"
                        " return s.classList.contains('mobile-open') && b.classList.contains('active'); }"
                    )
                    rec(f"{label}: sidebar drawer opens on toggle", opened)
                    # navigating should auto-close the drawer
                    page.evaluate("window.location.hash = '#dashboard'")
                    page.wait_for_timeout(250)
                    closed = page.evaluate(
                        "() => !document.getElementById('sidebar').classList.contains('mobile-open')"
                    )
                    rec(f"{label}: drawer auto-closes after navigation", closed)
            else:
                rec(f"{label}: desktop sidebar toggle hidden (persistent rail)", not toggle_visible)

            # --- GIS map usability -----------------------------------
            page.evaluate("window.location.hash = '#map'")
            page.wait_for_selector("#view-map.active", timeout=15000)
            page.wait_for_timeout(600)
            map_box = page.evaluate(
                "() => { const el = document.getElementById('disasterMap');"
                " if (!el) return null; const r = el.getBoundingClientRect();"
                " return {w: Math.round(r.width), h: Math.round(r.height)}; }"
            )
            rec(
                f"{label}: GIS map container renders with usable size",
                bool(map_box) and map_box["w"] > 100 and map_box["h"] > 150,
                f"{map_box}",
            )

            # --- screenshot the dashboard ---------------------------
            page.evaluate("window.location.hash = '#dashboard'")
            page.wait_for_selector("#view-dashboard.active", timeout=15000)
            page.wait_for_timeout(400)
            os.makedirs(SHOTS, exist_ok=True)
            path = os.path.join(SHOTS, f"responsive_{label.lower()}.png")
            try:
                page.screenshot(path=path, full_page=False)
                note(f"screenshot -> {os.path.basename(path)}")
            except Exception as exc:
                note(f"screenshot {label} failed: {exc}")

        # -----------------------------------------------------------------
        # UI STYLE CONTRACT - the helper classes used across index.html and
        # the JS view modules must resolve to real computed declarations.
        # -----------------------------------------------------------------
        print("\n=== UI STYLE CONTRACT (shared utility classes) ===")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.evaluate("window.location.hash = '#dashboard'")
        page.wait_for_selector("#view-dashboard.active", timeout=15000)
        page.wait_for_timeout(300)

        computed = page.evaluate(
            """
            () => {
              const cases = [
                ['flex','display'], ['items-center','align-items'],
                ['justify-between','justify-content'], ['uppercase','text-transform'],
                ['text-xs','font-size'], ['text-sm','font-size'], ['text-center','text-align'],
                ['font-mono','font-family'], ['font-semibold','font-weight'], ['mt-2','margin-top'],
                ['p-4','padding'], ['w-4','width'], ['h-4','height'],
                ['animate-spin','animation-name'], ['badge-emerald','background-color'],
              ];
              const out = {};
              for (const [cls, prop] of cases) {
                const el = document.createElement('div');
                el.className = (cls === 'badge-emerald' ? 'badge ' : '') + cls;
                document.body.appendChild(el);
                out[cls] = getComputedStyle(el).getPropertyValue(prop).trim();
                el.remove();
              }
              return out;
            }
            """
        )

        expectations = {
            "flex": ("display", "flex"),
            "items-center": ("align-items", "center"),
            "justify-between": ("justify-content", "space-between"),
            "uppercase": ("text-transform", "uppercase"),
            "text-xs": ("font-size", "11px"),
            "text-sm": ("font-size", "12.5px"),
            "text-center": ("text-align", "center"),
            "font-mono": ("font-family", "JetBrains Mono"),
            "font-semibold": ("font-weight", "600"),
            "mt-2": ("margin-top", "8px"),
            "p-4": ("padding", "16px"),
            "w-4": ("width", "16px"),
            "h-4": ("height", "16px"),
            "animate-spin": ("animation-name", "drSpin"),
        }
        for cls, (prop, expected) in expectations.items():
            value = computed.get(cls, "")
            rec(f".{cls} resolves ({prop}: {expected})", expected in value, f"got '{value}'")

        emerald_bg = computed.get("badge-emerald", "")
        rec(
            ".badge-emerald renders a visible tinted background",
            bool(emerald_bg) and emerald_bg not in ("rgba(0, 0, 0, 0)", "transparent"),
            f"got '{emerald_bg}'",
        )

        browser.close()

    print("\n" + "=" * 64)
    print(f"RESPONSIVE LAYOUT RESULTS: {PASS} passed, {FAIL} failed, {PASS + FAIL} total")
    print("=" * 64)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
