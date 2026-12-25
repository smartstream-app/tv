# XMLTV DK

Automatisk generering af danske XMLTV-programoversigter med dansk tekst og programbeskrivelse via GitHub Actions + GitHub Pages.

## Feeds (GitHub Pages)
- **Hovedfil (90 kanaler, 6–25 dage frem):** `https://smartstream-app.github.io/xmltv/guide.xml`  
  *(Opdateres automatisk mandag, onsdag, fredag og søndag kl. 02:30 UTC)*
- **DR TVA Live (1 kanal, ~24 timer frem):** `https://smartstream-app.github.io/xmltv/tva.xml`  
  *(Opdateres automatisk 2 gange dagligt kl. 04:15 og 15:15 UTC)*
- **Status / helbredstjek:** `status_guide.json` og `status_tva.json` på samme base-URL.

## Fejlhåndtering & Notifikationer
- Sidste gode programdata gemmes i GitHub Actions cache pr. kanal, så midlertidige API-fejl ikke tømmer en kanal i XML-filen.
- Hvis en kanal fejler, publiceres de øvrige kanaler fortsat til `gh-pages`, hvorefter `notify_health.py` opretter/opdaterer et GitHub Issue (`epg-alert`) og markerer workflow-kørslen som fejlet, så GitHub sender e-mail-notifikation til kontoens ejer.
