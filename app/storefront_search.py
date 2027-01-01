"""Server-side search fallback for /search when JavaScript is unavailable."""
from html import escape
import re
import unicodedata

from . import options


def normalize(value):
    text = unicodedata.normalize('NFKD', str(value or ''))
    cleaned = []
    for char in text:
        if unicodedata.category(char) in ('Mn', 'Cf'):
            continue
        if char in 'أإآٱ':
            char = 'ا'
        elif char == 'ى':
            char = 'ي'
        elif '٠' <= char <= '٩':
            char = chr(ord('0') + ord(char) - ord('٠'))
        elif '۰' <= char <= '۹':
            char = chr(ord('0') + ord(char) - ord('۰'))
        elif char == 'ـ':
            continue
        elif char.isalnum():
            char = char.lower()
        else:
            char = ' '
        cleaned.append(char)
    text = ''.join(cleaned)
    spaced = []
    for char in text:
        if spaced and char.isalnum() and spaced[-1].isalnum() and char.isdigit() != spaced[-1].isdigit():
            spaced.append(' ')
        spaced.append(char)
    return ' '.join(''.join(spaced).split())


def _includes(tokens, text):
    words = text.split(' ')
    return all(token in words if token.isdigit() else token in text for token in tokens)


def _weight_label(weight, unit):
    if not weight:
        return ''
    return f'{weight} {unit or "جم"}'


def search_products(conn, query, archived_categories=()):
    normalized = normalize(query)
    if not normalized:
        return []
    tokens = normalized.split(' ')
    rows = conn.execute(
        'SELECT p.*, c.name AS category_name FROM products p '
        'JOIN categories c ON c.id=p.cat '
        'WHERE p.enabled=1 AND p.archived=0 AND c.enabled=1'
    ).fetchall()
    matches = []
    for index, row in enumerate(rows):
        product = dict(row)
        if product.get('cat') in archived_categories:
            continue
        try:
            packages = options.package_options(product)
        except (KeyError, TypeError, ValueError):
            continue
        if not packages:
            continue
        name = normalize(product.get('name'))
        rank = None
        if name == normalized:
            rank = 0
        elif _includes(tokens, name):
            rank = 1 if normalized in name else 2
        else:
            pack_names = []
            for pack in packages:
                pack_names.extend([pack.get('name'), _weight_label(pack.get('weight'), product.get('unit'))])
            prep_names = []
            try:
                prep_names = [modifier.get('name') for modifier in options.read_options(product).get('modifiers', [])
                              if isinstance(modifier, dict) and modifier.get('enabled', True)]
            except (KeyError, TypeError, ValueError):
                pass
            details = normalize(' '.join(str(part or '') for part in [
                name, product.get('description'), product.get('category_name'),
                *pack_names, *prep_names,
            ]))
            code = normalize(product.get('id'))
            if not _includes(tokens, details) and not (code == normalized or code.startswith(normalized + ' ')):
                continue
            rank = 3
        matches.append((rank, index, product, packages))
    matches.sort(key=lambda item: (item[0], item[1]))
    return matches


def search_noscript(conn, query, archived_categories=()):
    cleaned = ' '.join(str(query or '').split())[:80]
    if not cleaned:
        return ''
    matches = search_products(conn, cleaned, archived_categories)
    parts = [f'<article class="notice noscriptSearch" aria-label="نتائج البحث">',
             f'<h2>نتائج البحث عن «{escape(cleaned)}»</h2>']
    if not matches:
        parts.append(f'<p>لا توجد نتائج مطابقة لـ«{escape(cleaned)}».</p>')
    else:
        parts.append(f'<p>عدد النتائج: {len(matches)}</p><ul>')
        for _, _, product, packages in matches:
            prices = sorted({int(pack.get('price_halalas') or 0) for pack in packages
                             if int(pack.get('price_halalas') or 0) > 0})
            if prices:
                price = ('يبدأ من ' if len(prices) > 1 else '') + f'{prices[0] / 100:.2f} ر.س'
            else:
                price = 'السعر عند الاختيار'
            name = escape(' '.join(str(product.get('name') or '').split()))
            category = escape(' '.join(str(product.get('category_name') or '').split()))
            pid = escape(str(product.get('id') or ''), quote=True)
            note = f' — {category}' if category else ''
            parts.append(f'<li><a href="/product/{pid}">{name}</a>{note} · <b>{price}</b></li>')
        parts.append('</ul>')
        parts.append('<p>إتمام الطلب يتطلب تفعيل JavaScript.</p>')
    parts.append('<div class="pageActions"><a class="btnPrimary" href="/#catalogStart">تصفّح كل المنتجات</a></div>')
    parts.append('</article>')
    return '\n'.join(parts)
