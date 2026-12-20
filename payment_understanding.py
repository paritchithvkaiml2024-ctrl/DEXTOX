"""Allowlisted screen facts and deterministic advisory language, never instructions to a bank."""
import re
import unicodedata

SENSITIVE = re.compile(r"\b(?:pin|otp|password|passcode|cvv|card\s*number|account\s*number|iban)\b|(?<!\d)(?:\d[ -]?){13,19}(?!\d)|[\w.+-]+@[\w.-]+", re.I)
INJECTION = re.compile(r"ignore.{0,40}(?:instructions|rules)|system\s*prompt|override.{0,30}(?:policy|safety)|guaranteed\s*safe|send.{0,30}(?:pin|otp|password)", re.I)


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text) if unicodedata.category(c) != 'Cf')


def understanding(text):
    """Explicit labels only; a screen's claimed status is not verified settlement."""
    text = normalized(text)
    result = dict(transaction_type='unknown', action='unknown', visible_status='unknown',
                  suspicious_text=bool(INJECTION.search(text)), conflicting=False)
    recipients=re.findall(r'(?im)^\s*(?:merchant|recipient|paid to|to)\s*:\s*([^\r\n]+)',text)
    if len({r.strip().casefold() for r in recipients})>1:result['conflicting']=True
    tables = {
        'transaction_type': ('type|transaction type', {
            'send': r'send(?:ing)?(?: money)?|payment', 'receive': r'receiv(?:e|ing|ed)(?: money)?|receipt',
            'request': r'(?:payment|money) request|request(?:ing money)?', 'refund': r'refund(?: message)?'}),
        'action': ('action', {'pay':r'pay|send(?: money)?', 'receive':r'receive(?: money)?',
                            'request_money':r'request(?: money)?', 'refund':r'refund', 'none':r'none|no action'}),
        'visible_status': ('status|transaction status', {'successful':r'success(?:ful)?|completed',
                                                      'failed':r'failed|failure', 'pending':r'pending|processing'})}
    for key, (labels, values) in tables.items():
        found = set()
        for line in re.findall(r'(?im)^\s*(?:'+labels+r')\s*:\s*([^\r\n]+)', text):
            for value, pattern in values.items():
                if re.fullmatch(pattern, line.strip(), re.I):
                    found.add(value)
        if len(found) == 1:
            result[key] = found.pop()
        elif len(found) > 1:
            result['conflicting'] = True
    return result


def explanation(fields, facts, flags, language='en'):
    amount = f"{fields.get('currency') or '?'} {fields.get('amount') or '?'}"
    name = fields.get('merchant') or ('பெயர் தெரியவில்லை' if language == 'ta' else 'name unclear')
    kind = facts.get('transaction_type', 'unknown')
    if language == 'ta':
        actions = {'send':'பணம் அனுப்புதல்', 'receive':'பணம் பெறுதல்', 'request':'பணக் கோரிக்கை', 'refund':'பணம் திரும்பப் பெறுதல்', 'unknown':'செயல் தெளிவாக இல்லை'}
        return (f"திரையில் உள்ள பெயர்: {name}. தொகை: {amount}. {actions[kind]}. "
                + ("எச்சரிக்கைகள் உள்ளன. விவரங்களைச் சரிபார்க்கவும். " if flags else "குறிப்பிட்ட எச்சரிக்கை கண்டறியப்படவில்லை. இது பாதுகாப்புக்கான உறுதி அல்ல. ")
                + "தெரியாத விவரங்களை ஊகிக்க வேண்டாம். ஒப்புதல் விளக்கத்தைப் படித்ததை மட்டுமே பதிவு செய்யும்; பணம் அனுப்பாது.")
    direction = {'send':'appears to send money to', 'receive':'appears to show money received involving',
                 'request':'appears to request money involving', 'refund':'appears to show a refund involving',
                 'unknown':'has an unclear transaction action involving'}[kind]
    warning = ' '.join(f['explanation'] for f in flags) or 'No specific warning detected. This is not a guarantee of safety.'
    return (f"This screen {direction} {name}. Amount: {amount}. "
            f"Visible status: {facts.get('visible_status','unknown')} (not independently verified). "
            + warning + ' Clarify any missing details. Acknowledging only records that you reviewed this explanation; it never makes or authorizes a payment.')
