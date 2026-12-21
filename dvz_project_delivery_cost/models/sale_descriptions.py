"""Display text for costing snapshots. No changes to product or accounting keys."""
from collections import defaultdict
import re


def _related(record, *names):
    """Follow only installed relations. Optional accounting links vary by module."""
    for name in names:
        if record and name in getattr(record, '_fields', {}):
            value = record[name]
            if not value:
                continue
            if isinstance(value, (list, tuple)) or hasattr(value, '__iter__') and hasattr(value, '_name'):
                yield from value
            elif hasattr(value, '_name'):
                yield value


def _text(record, name='name'):
    return ((getattr(record, name, '') if record else '') or '').strip()


def _key(label):
    return ' '.join(label.split()).casefold()


def _distinct(values):
    return '\n'.join(dict.fromkeys(text for text in values if text))


class SaleDescriptions:
    """Index only eligible sales lines from the selected company/project/SO."""

    def __init__(self, sales):
        self.by_id = {}
        self.by_product = defaultdict(list)
        self.by_text = defaultdict(list)
        for sale in sales:
            if not sale.product_id or sale.display_type or sale.is_downpayment:
                continue
            if sale.id in self.by_id:
                continue
            self.by_id[sale.id] = sale
            self.by_product[sale.product_id.id].append(sale)
            for label in (_text(sale), _text(sale.product_id, 'default_code')):
                if label:
                    self.by_text[_key(label)].append(sale)

    def for_product(self, product_id):
        # A single summary row may represent several different SO descriptions.
        return _distinct(_text(s) for s in self.by_product.get(product_id, ()))

    def resolve(self, analytic, journal, purchase=False):
        """Prefer explicit sales links. Never assign an arbitrary same-product line."""
        origins = list(_related(journal, 'cogs_origin_id'))
        sources = [journal, analytic, *origins, purchase]
        stock = list(_related(journal, 'stock_move_id'))
        stock.extend(_related(journal.move_id, 'stock_move_id'))
        sources.extend(stock)
        product = (journal.product_id or getattr(analytic, 'product_id', False)
                   or (getattr(origins[0], 'product_id', False) if len(origins) == 1 else False)
                   or getattr(purchase, 'product_id', False)
                   or (stock[0].product_id if len(stock) == 1 else False))
        labels = list(filter(None, map(_text, [journal, *origins, analytic, purchase])))
        matches = self._matching_lines(sources, product, labels)
        if not product and len({s.product_id.id for s in matches}) == 1:
            product = matches[0].product_id
        description = _distinct(_text(s) for s in matches)
        if not description:
            account = journal.account_id
            account_text = {_key(_text(account, field)) for field in ('name', 'display_name', 'code')}
            description = next((label for label in labels if _key(label) not in account_text), '')
        return product, description or _text(product)

    def for_purchase(self, line):
        matches = self._matching_lines([line], line.product_id, [_text(line)])
        return _distinct(_text(s) for s in matches) or _text(line) or _text(line.product_id, 'display_name')

    def _matching_lines(self, sources, product, labels):
        linked = False
        matches = []
        for source in sources:
            links = [s for s in _related(source, 'sale_line_ids', 'sale_line_id', 'so_line', 'so_line_id')
                     if getattr(s, '_name', '') == 'sale.order.line']
            if not links:
                continue
            linked = True
            matches = [self.by_id[s.id] for s in links if s.id in self.by_id and
                       (not product or self.by_id[s.id].product_id.id == product.id)]
            if matches:
                break

        if not linked:
            # Exact text or a bracketed product reference may identify a row
            # with no product on the journal. Never use vendor, amount or position.
            for label in labels:
                code = re.match(r'^\[([^\]]+)\]', label)
                for key in (_key(label), _key(code[1]) if code else ''):
                    candidates = [s for s in self.by_text.get(key, ())
                                  if not product or s.product_id.id == product.id]
                    if len({(s.product_id.id, _text(s)) for s in candidates}) == 1:
                        matches = candidates[:1]
                        break
                if matches:
                    break
            if not matches and product:
                candidates = self.by_product.get(product.id, ())
                if len({_text(s) for s in candidates}) == 1:
                    matches = candidates[:1]

        return matches
