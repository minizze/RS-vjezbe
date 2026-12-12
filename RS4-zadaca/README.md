# RS4 – Konkurentna obrada zahtjeva prema poslužitelju "Kamere"

Python klijent (`aiohttp`) koji dohvaća očitanja šest simuliranih prometnih kamera
i mjeri kako broj istodobnih zahtjeva utječe na trajanje dohvata.

- Poslužitelj: `https://fipubot.unipu.hr/rs3`
- Interval u svim mjerenjima: `jutro`
- Zadatak rađen samostalno.

## Pokretanje

```bash
python3 -m venv .venv
.venv/bin/pip install aiohttp
cp .env.example .env          # upisati RS_EMAIL i RS_LOZINKA
.venv/bin/python klijent.py <zadatak>
```

| Naredba | Što radi |
|---|---|
| `zadatak0` | health, prijava i popis kamera |
| `zadatak1` | sekvencijalni i konkurentni dohvat (semafor 2 i 6) |
| `zadatak2` | scenariji na PU-02, retry i backoff (točke 1–3) |
| `zadatak2_4` | 160 konkurentnih zahtjeva, samo prvi pokušaji |
| `zadatak2_5` | 160 konkurentnih zahtjeva s čekanjem prema `Retry-After` |
| `zadatak3` | jedan zahtjev za RO-02 na zajednički znak |

Lozinka se čita iz datoteke `.env`, koja nije dio repozitorija (`.gitignore`).
JWT token se dobiva prijavom pri svakom pokretanju i nigdje se ne sprema.

## Zadatak 0 – Pristup poslužitelju

### Rute (Swagger)

| Metoda | Putanja | Autorizacija |
|---|---|---|
| GET | `/health` | – |
| POST | `/auth/register` | – |
| POST | `/auth/login` | – |
| GET | `/kamere` | Bearer JWT |
| GET | `/kamere/{kamera_id}/ocitanje` | Bearer JWT (query: `interval`, `scenarij`, `pokusaj`) |

### curl naredbe

Lozinka i token su u varijablama (`RS_EMAIL`, `RS_LOZINKA`, `TOKEN`):

```bash
TOKEN=$(curl -s -X POST https://fipubot.unipu.hr/rs3/auth/login \
  -H "Content-Type: application/json" \
  -d "{\"unipu_email\": \"$RS_EMAIL\", \"lozinka\": \"$RS_LOZINKA\"}" \
  | python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

curl https://fipubot.unipu.hr/rs3/kamere -H "Authorization: Bearer $TOKEN"
```

### Ispis

```
GET /health -> 200 {'status': 'ok, živ sam i zdrav!'}
POST /auth/login -> 200 (token vrijedi 3600 s)

GET /kamere -> 6 kamera:
Oznaka   Grad       Ulaz
PU-01    Pula       sjever
PU-02    Pula       jug
RO-01    Rovinj     sjever
RO-02    Rovinj     jug
PO-01    Poreč      sjever
PO-02    Poreč      jug
```

## Zadatak 1 – Sekvencijalni i konkurentni dohvat podataka

Sva mjerenja koriste zajedničku `aiohttp.ClientSession`. Konkurentni dohvat koristi
`asyncio.gather()` i `asyncio.Semaphore`. Vrijeme se mjeri od slanja prvog zahtjeva
za očitanje do primitka posljednjeg odgovora.

| Način dohvata | Izmjereno trajanje (s) | Broj uspješnih očitanja |
|---|---|---|
| Sekvencijalno | 2.16 | 6 |
| Konkurentno, **najviše 2 aktivna zahtjeva** | 0.95 | 6 |
| Konkurentno, **najviše 6 aktivnih zahtjeva** | 0.38 | 6 |

**Objašnjenje:** Sekvencijalno svaki zahtjev čeka da prethodni završi pa se oko 0,3 s
čekanja poslužitelja zbraja šest puta (≈ 2,2 s), s ograničenjem 2 zahtjevi idu u tri
vala (≈ 0,9 s), a s ograničenjem 6 svih šest zahtjeva čeka istodobno pa ukupno traje
otprilike koliko i jedan zahtjev (≈ 0,4 s).

### Ispis

```
POST /auth/login -> 200 (token vrijedi 3600 s)
Interval: jutro, kamere: PU-01, PU-02, RO-01, RO-02, PO-01, PO-02

Sekvencijalno: 2.16 s, uspješnih očitanja 6/6, ukupno vozila 245
  PU-01  Pula     sjever  vozila: 3
  PU-02  Pula     jug     vozila: 22
  RO-01  Rovinj   sjever  vozila: 86
  RO-02  Rovinj   jug     vozila: 43
  PO-01  Poreč    sjever  vozila: 65
  PO-02  Poreč    jug     vozila: 26

Konkurentno, najviše 2 aktivna zahtjeva: 0.95 s, uspješnih očitanja 6/6, ukupno vozila 189
  PU-01  Pula     sjever  vozila: 25
  PU-02  Pula     jug     vozila: 55
  RO-01  Rovinj   sjever  vozila: 7
  RO-02  Rovinj   jug     vozila: 46
  PO-01  Poreč    sjever  vozila: 19
  PO-02  Poreč    jug     vozila: 37

Konkurentno, najviše 6 aktivnih zahtjeva: 0.38 s, uspješnih očitanja 6/6, ukupno vozila 302
  PU-01  Pula     sjever  vozila: 62
  PU-02  Pula     jug     vozila: 88
  RO-01  Rovinj   sjever  vozila: 5
  RO-02  Rovinj   jug     vozila: 2
  PO-01  Poreč    sjever  vozila: 83
  PO-02  Poreč    jug     vozila: 62
```

Zbrojevi vozila razlikuju se između mjerenja jer poslužitelj pri svakom očitanju
nasumično generira broj vozila.

## Zadatak 2 – Testiranje konkurentnosti

```bash
.venv/bin/python klijent.py zadatak2
```

### 2.1 Scenariji na kameri PU-02

| Zahtjev | HTTP status |
|---|---|
| `scenarij=normalno` | 200 |
| `scenarij=poteskoce`, `pokusaj=1` | 503 |
| `scenarij=poteskoce`, `pokusaj=2` | 200 |

### 2.2 i 2.3 Retry i eksponencijalni backoff

Korutina `dohvati_s_retry` na odgovor `503` ili istek vremena ponavlja zahtjev s
povećanim parametrom `pokusaj` (najviše 3 pokušaja). Prije 2. pokušaja čeka 0,5 s,
prije 3. pokušaja 1 s (`asyncio.sleep`). Uspješan odgovor vraća odmah.

- **PU-02, `poteskoce`:** klijent sam dolazi do očitanja u 2. pokušaju.
- **RO-02, `poteskoce`, timeout 1 s:** poslužitelj odgovara tek nakon 3 s, pa sva tri
  pokušaja istječu; ukupno ≈ 4,5 s (3 × 1 s + 0,5 s + 1 s čekanja).

```
2.1 Ručni test scenarija na PU-02
  scenarij=normalno, pokusaj=1 -> 200 (vozila: 57)
  scenarij=poteskoce, pokusaj=1 -> 503 (Kamera je privremeno nedostupna.)
  scenarij=poteskoce, pokusaj=2 -> 200 (vozila: 70)

2.2 Retry: PU-02, scenarij=poteskoce
  PU-02: pokušaj 1 -> 503 (0.01 s)
  PU-02: čekam 0.5 s prije pokušaja 2
  PU-02: pokušaj 2 -> 200 (0.41 s)
  => očitanje: PU-02 Pula jug, vozila: 74

2.3 Backoff: RO-02, scenarij=poteskoce, timeout 1 s
  RO-02: pokušaj 1 -> istek vremena (1.00 s)
  RO-02: čekam 0.5 s prije pokušaja 2
  RO-02: pokušaj 2 -> istek vremena (1.00 s)
  RO-02: čekam 1.0 s prije pokušaja 3
  RO-02: pokušaj 3 -> istek vremena (1.00 s)
  => bez očitanja (status None): neuspjeh nakon 3 pokušaja
  ukupno trajanje: 4.51 s
```

### 2.4 160 konkurentnih zahtjeva (prvi pokušaji)

```bash
.venv/bin/python klijent.py zadatak2_4
```

160 zahtjeva za očitanje (`scenarij=normalno`) raspoređeno je redom po svih šest kamera.
Semafor je uklonjen, a zajednička sesija koristi `aiohttp.TCPConnector(limit=160)`,
pa svih 160 zahtjeva može biti aktivno istodobno.

| Status prvog pokušaja | Broj zahtjeva |
|---|---|
| 200 | 120 |
| 429 | 40 |

Poslužitelj je za odbijene zahtjeve vratio zaglavlje **`Retry-After: 30`** i poruku
*"Previše istodobnih očitanja."*, što znači da istodobno obrađuje najviše 120 očitanja
jednog studenta.

```
2.4 Šaljem 160 konkurentnih zahtjeva (samo prvi pokušaji, scenarij=normalno)...
  trajanje: 0.61 s
  statusi prvih pokušaja:
    200: 120
    429: 40
  Retry-After (odbijeni zahtjevi):
    30: 40
  poruke (detail) odbijenih zahtjeva:
    Previše istodobnih očitanja.: 40
```

### 2.5 Automatsko čekanje nakon 429

```bash
.venv/bin/python klijent.py zadatak2_5
```

Na odgovor `429` korutina `dohvati_s_retry` pročita broj sekundi iz zaglavlja
`Retry-After`, pričeka toliko (`asyncio.sleep`) i ponovi samo taj zahtjev, ako je
preostao još koji pokušaj. Svih 40 odbijenih zahtjeva uspjelo je u 2. pokušaju,
nakon 30 s čekanja, pa je pokus trajao ≈ 31 s.

```
2.5 Šaljem 160 konkurentnih zahtjeva s retryjem (429 -> čekanje prema Retry-After)...
  trajanje: 30.83 s
  statusi prvih pokušaja:
    200: 120
    429: 40
  konačni statusi:
    200: 160
  broj pokušaja po zahtjevu:
    1: 120
    2: 40
  odbijeno u 1. pokušaju (429): 40, od toga naknadno uspjelo: 40
```

## Zadatak 3 – Istodobna očitanja različitih studenata

```bash
.venv/bin/python klijent.py zadatak3
```

Klijent se prijavi unaprijed, a na zajednički znak (Enter) pošalje **jedan** zahtjev
za kameru `RO-02` sa `scenarij=poteskoce`, `pokusaj=1` i timeoutom od 5 s, bez
ponovnog pokušaja. Ispisuje vrijeme slanja, HTTP status te, u slučaju odgovora `429`,
zaglavlje `Retry-After` i polje `detail`.

**Pokus je odrađen samostalno** jer nisam imao drugog sudionika.

| Broj sudionika | HTTP status prvog pokušaja | Retry-After |
|---|---|---|
| 1 | 200 (≈ 3,1 s) | – |

S jednim sudionikom (jednim JWT tokenom) ograničenje broja istodobnih studenata nije
moguće doseći: više zahtjeva s istim tokenom poslužitelj broji kao jednog studenta
(to je ograničenje od 120 istodobnih očitanja iz točke 2.4). Zato odgovor `429` s
porukom u polju `detail` nije dobiven.

**PITANJE:** Koliko zahtjeva od različitih studenata poslužitelj može istovremeno
obrađivati? — *nije utvrđeno (pokus s jednim sudionikom).*

```
POST /auth/login -> 200 (token vrijedi 3600 s)

Spreman. Pritisnite Enter na zajednički znak za početak...
Zahtjev poslan u 22:56:12
Status: 200 (3.12 s)
Očitanje: RO-02 Rovinj jug, vozila: 97
```
