"""Opt-in Chromium acceptance against a disposable local app server."""
import os

import pytest


def test_admin_catalog_focus_and_csrf_in_chromium():
    if os.environ.get('LEAFREEF_BROWSER_ACCEPTANCE') != '1':
        pytest.skip('explicit LEAFREEF_BROWSER_ACCEPTANCE=1 required for local browser acceptance')
    pytest.importorskip('httpx')
    pytest.importorskip('PIL')
    pytest.importorskip('playwright.sync_api', reason='Playwright/Chromium acceptance unavailable')
    from scripts.check_catalog_browser import main

    main()
