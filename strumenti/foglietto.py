"""Foglietto della Santa Messa: un foglio A4 al giorno (una facciata, al massimo fronte e retro).

Prende dalla pagina "Liturgia del giorno" della Conferenza Episcopale Italiana solo le letture, il salmo e il Vangelo,
senza cambiarne il testo, e li impagina in foglietti/AAAA-MM-GG.pdf con la fonte in fondo.
Le note legali di chiesacattolica.it ne permettono la riproduzione per fini formativi, senza lucro, integrale e con la fonte.
Lo avvia ogni notte .github/workflows/foglietto.yml. Prova con un file: python foglietto.py AAAA-MM-GG pagina.html
"""
import datetime, pathlib, re, sys, time, urllib.request
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

QUI = pathlib.Path(__file__).resolve().parent.parent
USCITA = QUI / 'foglietti'
FONTE = 'https://www.chiesacattolica.it/liturgia-del-giorno/?data-liturgia='
GIORNI = 7  # quanti giorni preparare in anticipo

ESTRAI = r'''h => {
  const D = new DOMParser().parseFromString(h, 'text/html'), parti = [];
  const pulisci = n => {
    if (n.nodeType === 3) return n.textContent.replace(/&/g, '&amp;').replace(/</g, '&lt;');
    if (n.nodeType !== 1 || ['SCRIPT', 'STYLE', 'IFRAME'].includes(n.tagName)) return '';
    const c = [...n.childNodes].map(pulisci).join(''), t = n.tagName.toLowerCase();
    if (t === 'br') return '<br>';
    if (n.classList.contains('cci-liturgia-giorno-testo-rosso')) return '<span class="r">' + c + '</span>';
    if (['p', 'strong', 'b', 'em', 'i'].includes(t)) return c.trim() ? `<${t}>${c}</${t}>` : '';
    return c;
  };
  for (const e of D.querySelectorAll('.cci-liturgia-giorno-dettagli-content')) {
    const t = (e.querySelector('h2')?.textContent || '').trim();
    if (!/lettura|salmo|cantico|epistola|^vangelo/i.test(t)) continue;
    parti.push({t, s: (e.querySelector('h3')?.textContent || '').trim(), v: (e.querySelector('.cci-liturgia-giorno-section-versetto')?.textContent || '').trim(),
      c: [...e.querySelectorAll('.cci-liturgia-giorno-section-content')].map(x => [...x.childNodes].map(pulisci).join('')).join('').replace(/(\s|&nbsp;)*<br>((\s|\u00a0|&nbsp;)*<br>)+/g, '<span class="sp"></span>').replace(/(<span class="sp"><\/span>|<br>)+\s*<\/p>/g, '</p>')});
  }
  const titolo = D.title.replace(/^Liturgia del giorno \d+ \S+ \d+ -\s*/i, '').replace(/\s*-?\s*sito ufficiale della CEI.*$/i, '').trim();
  return {titolo, parti};
}'''

CSS = '''
@font-face{font-family:Jost;src:url(FONTS/jost.woff2);font-weight:100 900}
@font-face{font-family:Atkinson;src:url(FONTS/atkinson-400.woff2);font-weight:400}
@font-face{font-family:Atkinson;src:url(FONTS/atkinson-700.woff2);font-weight:700}
@font-face{font-family:Bodoni;src:url(FONTS/bodoni.woff2);font-weight:400 900}
@page{size:A4;margin:11mm 13mm 16mm}
*{box-sizing:border-box}body{margin:0;font:CORPOpt/1.32 Atkinson,sans-serif;color:#1d1314}
header{display:flex;justify-content:space-between;align-items:flex-end;gap:8mm;padding-bottom:2.5mm;border-bottom:1.2mm solid #8f3d2a;margin-bottom:4mm}
header b{display:block;font:500 21pt/1.05 Bodoni,serif}header span{font:400 10.5pt/1.3 Jost,sans-serif}
header div:last-child{text-align:right;font:500 12.5pt/1.25 Jost,sans-serif;max-width:88mm}header small{display:block;font:400 9.5pt/1.25 Jost,sans-serif;color:#8f3d2a}
main{columns:2;column-gap:8mm;column-rule:.2mm solid #cbb}
h2{margin:0 0 .15em;font:600 1.22em/1.2 Jost,sans-serif;color:#8f3d2a;break-after:avoid}h3{margin:0 0 .35em;font:italic 400 1em/1.3 Atkinson,sans-serif;break-after:avoid}
section{margin:0 0 1em}p{margin:0 0 .45em;orphans:3;widows:3}.r{color:#b0432f}.sp{display:block;height:.5em}
'''
PIEDE = '''<div style="width:100%;margin:0 13mm;padding-top:1mm;border-top:.2mm solid #999;font:7pt Arial,sans-serif;color:#333;display:flex;justify-content:space-between;gap:6mm">
<span>Testi: Conferenza Episcopale Italiana, www.chiesacattolica.it/liturgia-del-giorno. Testo biblico © Fondazione di Religione Santi Francesco d’Assisi e Caterina da Siena.</span><span>sangiuseppevercelli.it</span></div>'''
SETTIMANA = 'lunedì martedì mercoledì giovedì venerdì sabato domenica'.split()
MESI = 'gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre'.split()


def scarica(giorno):
    r = urllib.request.Request(FONTE + giorno.strftime('%Y%m%d'), headers={'User-Agent': 'FogliettoParrocchiaSanGiuseppe/1.0 (+https://sangiuseppevercelli.it)'})
    return urllib.request.urlopen(r, timeout=60).read().decode('utf-8')


def componi(pagina, giorno, html):
    d = pagina.evaluate(ESTRAI, html)
    nomi = ' '.join(p['t'].lower() for p in d['parti'])
    if 'vangelo' not in nomi or 'lettura' not in nomi or min(len(p['c']) for p in d['parti']) < 40:
        print(giorno, 'testi non ancora pubblicati o incompleti: salto'); return
    data = f"{SETTIMANA[giorno.weekday()].capitalize()} {'1º' if giorno.day == 1 else giorno.day} {MESI[giorno.month - 1]} {giorno.year}"
    def pdf(corpo, breve=False):
        corpi = ''.join(f"<section><h2>{p['t']}{' · ' + p['v'] if p['v'] else ''}</h2>{'<h3>' + p['s'] + '</h3>' if p['s'] else ''}"
                        f"{re.split('<span class=.r.>Forma breve', p['c'])[0] if breve else p['c']}</section>" for p in d['parti'])
        f = QUI / 'foglietti' / '.prova.html'
        f.write_text(f"<!DOCTYPE html><html lang=it><meta charset=utf-8><title>Foglietto della Santa Messa, {data}</title><style>{CSS.replace('CORPO', str(corpo)).replace('FONTS', '../fonts')}</style>"
                     f"<header><div><b>Parrocchia San Giuseppe</b><span>Vercelli</span></div><div>{data}<small>{d['titolo']}</small></div></header><main>{corpi}</main>", encoding='utf-8')
        pagina.goto(f.as_uri()); pagina.evaluate('document.fonts.ready')
        b = pagina.pdf(prefer_css_page_size=True, print_background=True, display_header_footer=True, header_template='<span></span>', footer_template=PIEDE)
        f.unlink()
        return b, len(re.findall(rb'/Type\s*/Page\b(?!s)', b))
    # Una facciata se il carattere resta leggibile, altrimenti fronte e retro.
    for facciate, misure in ((1, (13, 12.5, 12, 11.5, 11, 10.5)), (2, (13, 12.5, 12, 11.5, 11, 10.5, 10, 9.5, 9, 8.5))):
        for breve in ((False,) if facciate == 1 else (False, True)):
            for corpo in misure:
                b, n = pdf(corpo, breve)
                if n <= facciate:
                    (USCITA / f'{giorno}.pdf').write_bytes(b); print(giorno, f'{n} facciate, carattere {corpo}', '(solo forma lunga)' if breve else ''); return
    b, n = pdf(10); (USCITA / f'{giorno}.pdf').write_bytes(b); print(giorno, f'lettura lunghissima: {n} facciate')


if __name__ == '__main__':
    USCITA.mkdir(exist_ok=True)
    oggi = datetime.datetime.now(ZoneInfo('Europe/Rome')).date()
    errori = 0
    with sync_playwright() as p:
        try: b = p.chromium.launch(channel='chrome')
        except Exception: b = p.chromium.launch()
        pagina = b.new_page()
        if len(sys.argv) == 3:
            componi(pagina, datetime.date.fromisoformat(sys.argv[1]), pathlib.Path(sys.argv[2]).read_text(encoding='utf-8')); sys.exit()
        for f in USCITA.glob('*.pdf'):
            if f.stem < str(oggi - datetime.timedelta(days=1)): f.unlink()
        for n in range(GIORNI + 1):
            g = oggi + datetime.timedelta(days=n)
            if (USCITA / f'{g}.pdf').exists(): continue
            try: componi(pagina, g, scarica(g))
            except Exception as e: errori += 1; print(g, 'errore:', e)
            time.sleep(3)
    sys.exit(errori > 0 and not (USCITA / f'{oggi}.pdf').exists())
