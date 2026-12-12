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
.venv/bin/python klijent.py zadatak0
.venv/bin/python klijent.py zadatak1
```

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
