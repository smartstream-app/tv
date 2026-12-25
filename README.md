# XMLTV DK (3-delt EPG med `.xml` og `.xml.gz`)

Automatisk generering af 91 danske TV-kanaler med dansk tekst og programbeskrivelse via GitHub Actions + GitHub Pages — opdelt efter hvor mange dage frem de enkelte kanaler udgiver programoversigt, så både server og app kun henter det nødvendige.

## Feeds (GitHub Pages)

### 1. Kort horisont: 1–2 dage (1 kanal: `DR TVA Live`)
- **Pakket (`gzip -9`):** `https://smartstream-app.github.io/xmltv/guide_1_2d.xml.gz`
- **Ukomprimeret:** `https://smartstream-app.github.io/xmltv/guide_1_2d.xml`
- **Status:** `https://smartstream-app.github.io/xmltv/status_1_2d.json`
- *Opdateres automatisk 2x dagligt (kl. 04:15 og 15:15 UTC). App-interval: dagligt.*

### 2. Mellem horisont: 6–7 dage (11 kanaler: `Viaplay Sport News`, `SkyShowtime 1/2`, `Viasat Golf`, `V crime`, `V classics`, `HISTORY 2`, `Love Nature`, `Nicktoons`, `BBC Earth`, `Folketinget`)
- **Pakket (`gzip -9`):** `https://smartstream-app.github.io/xmltv/guide_6_7d.xml.gz`
- **Ukomprimeret:** `https://smartstream-app.github.io/xmltv/guide_6_7d.xml`
- **Status:** `https://smartstream-app.github.io/xmltv/status_6_7d.json`
- *Opdateres automatisk 4x ugentligt (tir, tor, lør, søn kl. 03:00 UTC). App-interval: hver 3.–4. dag.*

### 3. Lang horisont: 14–29 dage (79 kanaler: `DR1/2/Ramasjang`, alle `TV 2`-kanaler & regioner, `TV3`-kanaler, `Kanal 4/5`, `6'eren`, `Canal9`, `Eurosport 1/2`, `SPORT LIVE`, film-, dokumentar-, børne- og nabolandskanaler)
- **Pakket (`gzip -9`):** `https://smartstream-app.github.io/xmltv/guide_14_29d.xml.gz`
- **Ukomprimeret:** `https://smartstream-app.github.io/xmltv/guide_14_29d.xml`
- **Status:** `https://smartstream-app.github.io/xmltv/status_14_29d.json`
- *Opdateres automatisk 2x ugentligt (man og tor kl. 02:30 UTC). App-interval: 1x ugentligt.*

## Pakket download i appen
1. **Direkte `.xml.gz`:** Hent `.xml.gz`-URL'en og læs gennem `GZIPInputStream(inputStream)` i Android/Kotlin.
2. **HTTP Gzip på `.xml`:** GitHub Pages leverer også `.xml`-filerne med `Content-Encoding: gzip`, når HTTP-klienten sender `Accept-Encoding: gzip` (standard i `OkHttp` / `HttpURLConnection`).
