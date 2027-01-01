"""HTTP response security headers shared by the app and early ASGI rejections."""
import re


def apply_security_headers(req, resp):
    path = req.url.path
    private = (path.startswith(('/admin', '/api/'))
               or (path.startswith('/static/') and path.endswith('.html'))
               or path in {'/status', '/subscription', '/my-orders'})
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['Referrer-Policy'] = 'no-referrer' if path in {
        '/status', '/subscription', '/my-orders',
        '/static/status.html', '/static/subscription.html', '/static/my-orders.html'
    } else 'strict-origin-when-cross-origin'
    resp.headers['X-Frame-Options'] = 'DENY'
    resp.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    # Enforcing CSP: no inline script/style anywhere (JSON-LD data blocks
    # are not executable and are not blocked by script-src). blob: covers
    # admin image-upload previews (URL.createObjectURL); data: covers
    # CSS mask/background SVGs in admin.css and storefront assets.
    resp.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; "
        "script-src 'self'; font-src 'self'; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")
    if private or path == '/static/index.html':
        resp.headers['X-Robots-Tag'] = 'noindex'
    if private:
        cache_control = 'no-store'
    elif path.startswith('/static/') and not path.endswith('.html'):
        if re.search(r'(?:^|&)v=[A-Za-z0-9_.-]+(?:&|$)', req.url.query):
            cache_control = 'public, max-age=31536000, immutable'
        elif path.startswith('/static/fonts/'):
            cache_control = 'public, max-age=2592000'
        else:
            cache_control = 'public, max-age=604800'
    else:
        cache_control = 'public, max-age=300'
    resp.headers['Cache-Control'] = cache_control
    return resp
