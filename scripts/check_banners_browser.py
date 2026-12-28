"""Real mobile admin/store journeys on a disposable synthetic database."""
from io import BytesIO
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from PIL import Image
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory(prefix='leafreef-banner-browser-') as tmp:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        base=f'http://127.0.0.1:{port}';password=secrets.token_hex(24)
        env={**os.environ,'ADMIN_USER':'qa','ADMIN_PASSWORD':password,
             'LEAFREEF_DB':str(Path(tmp)/'qa.db'),'LEAFREEF_MEDIA':str(Path(tmp)/'media'),
             'LEAFREEF_DB_BACKEND':'sqlite','LEAFREEF_DATABASE_URL':'','PUBLIC_URL':f'http://localhost:{port}',
             'LEAFREEF_ALLOW_CHECKOUT':'0','LEAFREEF_ALLOW_LIVE_PAYMENTS':'0','MOYASAR_SECRET_KEY':''}
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base,trust_env=False) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/health').status_code==200:break
                    except httpx.RequestError:pass
                    assert server.poll() is None
                    time.sleep(.1)
                else:raise AssertionError('Disposable server unavailable')
            out=BytesIO();Image.new('RGB',(900,400),'#315b37').save(out,'PNG')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv('LEAFREEF_BROWSER_EXECUTABLE'))
                context=browser.new_context(http_credentials={'username':'qa','password':password,'origin':base})
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_viewport_size({'width':390,'height':900});page.goto(base+'/admin')
                page.locator('[data-panel="settings"]').first.click()
                page.locator('[data-settings-target=campaignSettingsHeading]').click()
                page.locator('#bannerSettings > summary').click()
                expect(page.locator('#bannerFields')).to_be_enabled()
                expect(page.locator('#bannerSort')).to_have_value('0')
                page.locator('#bannerTitle').fill('عرض <script> آمن')
                page.locator('#bannerText').fill('خضار مجهّزة لوصفاتك')
                page.locator('#bannerAlt').fill('صورة العرض')
                page.locator('#bannerActionLabel').fill('تسوّق العرض')
                expect(page.locator('#bannerPreviewAction')).to_have_text('تسوّق العرض')
                page.locator('#bannerFile').set_input_files({'name':'qa.png','mimeType':'image/png','buffer':out.getvalue()})
                page.locator('#bannerFit').select_option('contain')
                page.locator('#bannerEnabled').check()
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_contain_text('حُفظ البنر · ظاهر الآن')
                for width in (320,390,768,1280):
                    page.set_viewport_size({'width':width,'height':900})
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Admin overflow {width}'
                store=context.new_page()
                for width in (320,390,768,1280):
                    store.set_viewport_size({'width':width,'height':900});store.goto(base)
                    expect(store.locator('#storeBanners article')).to_have_count(1)
                    expect(store.locator('#storeBanners h2')).to_have_text('عرض <script> آمن')
                    img=store.locator('#storeBanners img');img.evaluate('(i)=>i.decode()')
                    assert img.evaluate("i=>i.naturalWidth>0&&getComputedStyle(i).objectFit==='contain'")
                    assert store.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Store overflow {width}'
                action = store.locator('#storeBanners').get_by_role('link', name='تسوّق العرض')
                expect(action).to_have_attribute('href', '#catalogStart')
                action.press('Enter')
                expect(store.locator('#catalogStart')).to_be_focused()
                page.locator('#bannerActionCategory').select_option('basics')
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_have_text('حُفظ البنر · ظاهر الآن')
                store.goto(base)
                expect(action).to_have_attribute('href','#catalogStart')
                with httpx.Client(base_url=base, auth=('qa',password),
                                  headers={'Origin':base}, trust_env=False) as admin_api:
                    admin_api.put('/api/admin/products/BAS-ONI-150',
                                  json={'price_halalas':500, 'enabled':True}).raise_for_status()
                store.goto(base)
                expect(action).to_have_attribute('href','/?category=basics#catalogStart')
                action.press('Enter')
                expect(store.locator('#categories [data-category="basics"]')).to_have_attribute('aria-pressed','true')
                expect(store.locator('#catalogStart')).to_be_focused()
                store.goto(base+'/?category=unavailable#catalogStart')
                expect(store.locator('#categories [data-category="all"]')).to_have_attribute('aria-pressed','true')

                page.set_viewport_size({'width':390,'height':900})
                page.locator('#bannerSchedule > summary').click()
                page.locator('#bannerStartsAt').fill('2099-01-01T09:00')
                page.locator('#bannerEndsAt').fill('2099-01-01T11:00')
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_contain_text('مجدول')
                expect(page.locator('.bannerListItem').first).to_contain_text('مجدول')
                store.reload()
                expect(store.locator('#storeBanners')).to_be_hidden()
                expect(page.locator('#bannerStartsAt')).to_have_value('2099-01-01T09:00')
                page.locator('#bannerStartsAt').fill('2000-01-01T09:00')
                page.locator('#bannerEndsAt').fill('2000-01-01T11:00')
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_have_text('حُفظ البنر · منتهي')
                expect(page.locator('.bannerListItem').first).to_contain_text('منتهي')

                page.locator('#bannerStartsAt').fill('')
                page.locator('#bannerEndsAt').fill('')
                page.locator('#bannerActionLabel').fill('')
                expect(page.locator('#bannerPreviewAction')).to_be_hidden()
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_have_text('حُفظ البنر · ظاهر الآن')
                store.reload()
                expect(store.locator('#storeBanners')).to_be_visible()
                expect(store.locator('#storeBanners a')).to_have_count(0)
                page.locator('#bannerTitle').fill('تعديل مؤقت')
                page.locator('#bannerQuickVisibility').click()
                expect(page.locator('#bannerStatus')).to_contain_text('احفظ تعديلات البنر')
                expect(page.locator('#bannerEnabled')).to_be_checked()
                page.locator('#bannerTitle').fill('عرض <script> آمن')
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_contain_text('ظاهر الآن')
                page.locator('#bannerQuickVisibility').click()
                expect(page.locator('#bannerStatus')).to_contain_text('مخفي')
                store.reload();expect(store.locator('#storeBanners')).to_be_hidden()
                page.locator('#bannerQuickVisibility').click()
                expect(page.locator('#bannerStatus')).to_contain_text('ظاهر الآن')
                store.reload();expect(store.locator('#storeBanners')).to_be_visible()
                page.locator('#bannerQuickVisibility').click()
                expect(page.locator('#bannerStatus')).to_contain_text('مخفي')
                store.reload();expect(store.locator('#storeBanners')).to_be_hidden()
                page.reload();page.locator('[data-panel="settings"]').first.click();page.locator('[data-settings-target=campaignSettingsHeading]').click();page.locator('#bannerSettings > summary').click()
                page.locator('.bannerListItem').first.click();expect(page.locator('#bannerPreviewImage')).to_be_visible()
                expect(page.locator('#bannerEnabled')).not_to_be_checked()
                image_before_duplicate = page.locator('#bannerPreviewImage').get_attribute('src')
                page.locator('#bannerDuplicate').click()
                expect(page.locator('#bannerStatus')).to_have_text('تم النسخ كمسودة مخفية')
                expect(page.locator('.bannerListItem')).to_have_count(2)
                expect(page.locator('#bannerTitle')).to_have_value('عرض <script> آمن (نسخة)')
                expect(page.locator('#bannerPreviewImage')).to_have_attribute('src', image_before_duplicate)
                expect(page.locator('#bannerEnabled')).not_to_be_checked()
                page.locator('#bannerArchive').click()
                expect(page.locator('#bannerStatus')).to_have_text('تمت أرشفة البنر')
                expect(page.locator('#bannerList .bannerListItem')).to_have_count(1)
                archived = page.locator('#bannerArchivedItems').get_by_role('button', name='استعادة عرض <script> آمن (نسخة)', exact=True)
                archived.click()
                expect(page.locator('#bannerStatus')).to_have_text('استُعيد البنر كمسودة مخفية')
                expect(page.locator('#bannerEnabled')).not_to_be_checked()
                expect(page.locator('#bannerPreviewImage')).to_have_attribute('src', image_before_duplicate)
                page.locator('#bannerTitle').fill('تعديل لم يحفظ')
                page.route('**/api/admin/banners/*',lambda route:route.fulfill(status=503,json={'detail':'خطأ اختباري'}))
                page.locator('#bannerForm button[type=submit]').click()
                expect(page.locator('#bannerStatus')).to_contain_text('خطأ اختباري')
                expect(page.locator('#bannerTitle')).to_have_value('تعديل لم يحفظ')
                assert not errors,errors
                browser.close()
                print('PASS: banner upload, publish, RTL 320/390/768/1280, hide/reload, failed-save retention')
        finally:
            server.terminate();server.wait(timeout=10)


if __name__=='__main__':main()
