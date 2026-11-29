// dom_distiller.js — uso: browser_evaluate({ function: <conteúdo deste arquivo> })
// Retorna { needsHuman, reason, url, count, dom } com até 65 elementos interativos visíveis.
() => {
  const MAX = 65;
  const SEL = 'input:not([type=hidden]),textarea,select,button,[role="button"],[role="checkbox"],[role="radio"],a[role="button"]';
  const clip = (s, n = 40) => (s || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const visible = el => {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity !== 0;
  };
  const labelOf = el => {
    if (el.labels && el.labels[0]) return el.labels[0].innerText;
    const by = el.getAttribute('aria-labelledby');
    if (by) { const l = document.getElementById(by.split(' ')[0]); if (l) return l.innerText; }
    return el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('title') ||
      el.getAttribute('name') || el.innerText || el.value || el.id || '';
  };

  document.querySelectorAll('[data-bot-id]').forEach(e => e.removeAttribute('data-bot-id'));
  const els = [...document.querySelectorAll(SEL)].filter(e => !e.disabled && visible(e)).slice(0, MAX);
  const lines = els.map((el, i) => {
    el.setAttribute('data-bot-id', String(i));
    const tag = el.tagName.toLowerCase();
    const type = el.getAttribute('type') || el.getAttribute('role') || '';
    let s = `[${i}] ${tag}${type ? `(${type})` : ''} "${clip(labelOf(el))}"`;
    const checkable = type === 'checkbox' || type === 'radio';
    const filled = checkable ? (el.checked || el.getAttribute('aria-checked') === 'true')
      : (tag === 'select' ? el.selectedIndex > 0 : ['input', 'textarea'].includes(tag) && !!el.value);
    if (filled) s += ' [FILLED]';
    if (el.required || el.getAttribute('aria-required') === 'true') s += ' *';
    if (tag === 'select') s += ` opts=[${[...el.options].slice(0, 12).map(o => clip(o.text, 18)).join('|')}${el.options.length > 12 ? '|…' : ''}]`;
    return s;
  });

  const text = (document.body.innerText || '').toLowerCase();
  const html = document.documentElement.innerHTML.toLowerCase();
  const checks = [
    ['captcha', /recaptcha|hcaptcha|captcha|turnstile|arkose|funcaptcha|are you a robot|not a robot/.test(html)],
    ['2fa/otp', /one[- ]time (pass)?code|verification code|enter the code|two[- ]factor|2fa|otp|authenticator app/.test(text) || !!document.querySelector('input[autocomplete="one-time-code"]')],
    ['phone', /verify (your )?(mobile|phone)|phone verification|we('ll| will) (text|call) you|sms code/.test(text)],
    ['payment/bank', /card number|credit card|debit card|cvv|cvc|expiration date|routing number|bank account|iban|swift|payment method/.test(text) || !!document.querySelector('input[autocomplete^="cc-"]')],
    ['tax W-8BEN', /w-8ben|w8ben|tax interview|tax information|taxpayer identification|\btin\b|foreign tax/.test(text)],
  ];
  const hit = checks.filter(c => c[1]).map(c => c[0]);
  return { needsHuman: hit.length > 0, reason: hit.join(',') || null, url: location.href, count: lines.length, dom: lines.join('\n') };
}
