"""Disposable admin status journey; never invokes the message worker/provider."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import httpx
from playwright.sync_api import sync_playwright, expect


def main():
    with tempfile.TemporaryDirectory(prefix='leafreef-notify-browser-') as tmp:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        base=f'http://127.0.0.1:{port}';password=secrets.token_hex(24)
        env={**os.environ,'ADMIN_USER':'qa','ADMIN_PASSWORD':password,'LEAFREEF_DB':str(Path(tmp)/'qa.db'),
             'LEAFREEF_DB_BACKEND':'sqlite','LEAFREEF_DATABASE_URL':'','PUBLIC_URL':f'http://localhost:{port}',
             'LEAFREEF_ALLOW_CHECKOUT':'1','LEAFREEF_ALLOW_LIVE_PAYMENTS':'0','MOYASAR_SECRET_KEY':'',
             'LEAFREEF_WHATSAPP_NOTIFY_ENABLED':'1','WHATSAPP_ACCESS_TOKEN':''}
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base,auth=('qa',password),trust_env=False, headers={'Origin': base}) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/health').status_code==200:break
                    except httpx.RequestError:pass
                    assert server.poll() is None;time.sleep(.1)
                else:raise AssertionError('Disposable server unavailable')
                # Complete launch content: opening is gated on a described,
                # pictured saleable product plus saved policies.
                api.put('/api/admin/products/BAS-ONI-150',json={'enabled':True,'price_halalas':550,'description':'بصل مقطع جاهز للطبخ'}).raise_for_status()
                zone=api.post('/api/admin/cities',json={'city':'أبها','fee_halalas':1000,'enabled':True});zone.raise_for_status()
                api.put('/api/admin/config',json={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':False,'moyasar_active':False,'minimum_halalas':0,'storefront_delivery_policy':'التوصيل في الموعد المختار','storefront_returns_policy':'الاسترجاع خلال يوم من الاستلام','storefront_privacy_policy':'خصوصية بيانات العميل محفوظة','storefront_terms':'شروط الشراء المعتمدة'}).raise_for_status()
                # Checkout requires a delivery slot; pick the first bookable
                # one from the public options API, as a customer would.
                options=api.get('/api/delivery-options',params={'zone_id':zone.json()['id']});options.raise_for_status()
                slot=next({'delivery_date':day['date'],'delivery_window_start':window['start'],
                           'delivery_window_end':window['end']}
                          for day in options.json()['days'] for window in day['windows']
                          if window['status']=='available')
                saved=api.post('/api/checkout',json={'customer':'عميل اصطناعي','phone':'0500000000','zone_id':zone.json()['id'],'method':'whatsapp','request_key':'b'*32,'items':[{'id':'BAS-ONI-150','quantity':1}],**slot})
                saved.raise_for_status();oid=saved.json()['id']
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv('LEAFREEF_BROWSER_EXECUTABLE'))
                context=browser.new_context(http_credentials={'username':'qa','password':password,'origin':base})
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                for width in (320,390,768,1280):
                    page.set_viewport_size({'width':width,'height':900});page.goto(base+'/admin')
                    page.locator('[data-panel="settings"]').click();page.locator('#whatsappNotifications summary').click()
                    expect(page.locator('#notificationStatus')).to_contain_text('غير مكتملة')
                    expect(page.locator('#notificationList')).to_contain_text('#'+oid)
                    expect(page.locator('#notificationList')).to_contain_text('في الانتظار')
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Overflow {width}'
                page.route('**/api/admin/notifications/whatsapp',lambda route:route.fulfill(status=503,json={}))
                page.locator('#refreshNotifications').click()
                expect(page.locator('#notificationStatus')).to_contain_text('تعذر تحديث')
                expect(page.locator('#notificationList')).to_contain_text('#'+oid)
                assert not errors,errors
                browser.close()
            print('PASS: queued notification, missing-configuration status, RTL widths, failed-refresh retention; no sends')
        finally:
            server.terminate();server.wait(timeout=10)


if __name__=='__main__':main()
