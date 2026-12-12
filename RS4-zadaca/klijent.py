"""
RS vježba - Konkurentna obrada zahtjeva prema poslužitelju "Kamere".

Pokretanje:
    .venv/bin/python klijent.py zadatak0

Email i lozinka čitaju se iz datoteke .env.
"""

import asyncio
import os
import sys
import time
from collections import Counter
from pathlib import Path

import aiohttp

BASE_URL = "https://fipubot.unipu.hr/rs3"
INTERVAL = "jutro"


# ---------------------------------------------------------------------------
# Pomoćne funkcije
# ---------------------------------------------------------------------------

def ucitaj_env(putanja: Path = Path(__file__).parent / ".env") -> None:
    """Učitava parove KLJUČ=vrijednost iz .env datoteke u os.environ."""
    if not putanja.exists():
        return
    for redak in putanja.read_text(encoding="utf-8").splitlines():
        redak = redak.strip()
        if not redak or redak.startswith("#") or "=" not in redak:
            continue
        kljuc, vrijednost = redak.split("=", 1)
        os.environ.setdefault(kljuc.strip(), vrijednost.strip())


def procitaj_podatke_za_prijavu() -> tuple[str, str]:
    ucitaj_env()
    email = os.environ.get("RS_EMAIL")
    lozinka = os.environ.get("RS_LOZINKA")
    if not email or not lozinka:
        sys.exit("Nedostaju RS_EMAIL i/ili RS_LOZINKA u datoteci .env (vidi .env.example).")
    return email, lozinka


async def provjeri_health(session: aiohttp.ClientSession) -> None:
    async with session.get(f"{BASE_URL}/health") as odgovor:
        podaci = await odgovor.json()
        print(f"GET /health -> {odgovor.status} {podaci}")


async def prijava(session: aiohttp.ClientSession, email: str, lozinka: str) -> str:
    """POST /auth/login – vraća access_token (JWT)."""
    tijelo = {"unipu_email": email, "lozinka": lozinka}
    async with session.post(f"{BASE_URL}/auth/login", json=tijelo) as odgovor:
        podaci = await odgovor.json()
        if odgovor.status != 200:
            sys.exit(f"Prijava nije uspjela ({odgovor.status}): {podaci.get('detail')}")
        print(f"POST /auth/login -> {odgovor.status} (token vrijedi {podaci['expires_in']} s)")
        return podaci["access_token"]


def auth_zaglavlje(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def dohvati_kamere(session: aiohttp.ClientSession, token: str) -> list[dict]:
    """GET /kamere – vraća popis kamera."""
    async with session.get(f"{BASE_URL}/kamere", headers=auth_zaglavlje(token)) as odgovor:
        odgovor.raise_for_status()
        return await odgovor.json()


async def zahtjev_ocitanje(
    session: aiohttp.ClientSession,
    token: str,
    kamera_id: str,
    scenarij: str = "normalno",
    pokusaj: int = 1,
    timeout: float | None = None,
) -> tuple[int, dict, str | None]:
    """GET /kamere/{kamera_id}/ocitanje – vraća (status, JSON tijelo, Retry-After).

    Ako je zadan timeout (u sekundama) i odgovor ne stigne na vrijeme,
    podiže se TimeoutError.
    """
    parametri = {"interval": INTERVAL, "scenarij": scenarij, "pokusaj": pokusaj}
    dodatno = {"timeout": aiohttp.ClientTimeout(total=timeout)} if timeout else {}
    async with session.get(
        f"{BASE_URL}/kamere/{kamera_id}/ocitanje",
        params=parametri,
        headers=auth_zaglavlje(token),
        **dodatno,
    ) as odgovor:
        tijelo = await odgovor.json(content_type=None)
        return odgovor.status, tijelo, odgovor.headers.get("Retry-After")


async def dohvati_ocitanje(
    session: aiohttp.ClientSession,
    token: str,
    kamera_id: str,
    scenarij: str = "normalno",
    pokusaj: int = 1,
    timeout: float | None = None,
) -> tuple[int, dict]:
    """Kao zahtjev_ocitanje, ali vraća samo (HTTP status, JSON tijelo)."""
    status, tijelo, _ = await zahtjev_ocitanje(
        session, token, kamera_id, scenarij, pokusaj, timeout
    )
    return status, tijelo


async def prijava_i_kamere(session: aiohttp.ClientSession) -> tuple[str, list[str]]:
    """Prijava + popis oznaka kamera (zajednički početak zadataka 1–3)."""
    email, lozinka = procitaj_podatke_za_prijavu()
    token = await prijava(session, email, lozinka)
    kamere = await dohvati_kamere(session, token)
    return token, [kamera["kamera_id"] for kamera in kamere]


# ---------------------------------------------------------------------------
# Zadatak 0 – Pristup poslužitelju
# ---------------------------------------------------------------------------

async def zadatak0() -> None:
    email, lozinka = procitaj_podatke_za_prijavu()
    async with aiohttp.ClientSession() as session:
        await provjeri_health(session)
        token = await prijava(session, email, lozinka)

        kamere = await dohvati_kamere(session, token)
        print(f"\nGET /kamere -> {len(kamere)} kamera:")
        print(f"{'Oznaka':<8} {'Grad':<10} Ulaz")
        for kamera in kamere:
            print(f"{kamera['kamera_id']:<8} {kamera['grad']:<10} {kamera['ulaz']}")


# ---------------------------------------------------------------------------
# Zadatak 1 – Sekvencijalni i konkurentni dohvat podataka
# ---------------------------------------------------------------------------

async def sekvencijalno(session, token, oznake) -> list[tuple[int, dict]]:
    rezultati = []
    for oznaka in oznake:
        rezultati.append(await dohvati_ocitanje(session, token, oznaka))
    return rezultati


async def konkurentno(session, token, oznake, max_aktivnih: int) -> list[tuple[int, dict]]:
    semafor = asyncio.Semaphore(max_aktivnih)

    async def ogranicen_dohvat(oznaka):
        async with semafor:
            return await dohvati_ocitanje(session, token, oznaka)

    return await asyncio.gather(*(ogranicen_dohvat(oznaka) for oznaka in oznake))


def ispisi_mjerenje(naziv: str, trajanje: float, rezultati: list[tuple[int, dict]]) -> tuple:
    uspjesni = [tijelo for status, tijelo in rezultati if status == 200]
    ukupno_vozila = sum(tijelo["broj_vozila"] for tijelo in uspjesni)
    print(f"\n{naziv}: {trajanje:.2f} s, uspješnih očitanja {len(uspjesni)}/{len(rezultati)}, "
          f"ukupno vozila {ukupno_vozila}")
    for status, tijelo in rezultati:
        if status == 200:
            print(f"  {tijelo['kamera_id']:<6} {tijelo['grad']:<8} {tijelo['ulaz']:<7} "
                  f"vozila: {tijelo['broj_vozila']}")
        else:
            print(f"  status {status}: {tijelo.get('detail')}")
    return naziv, trajanje, len(uspjesni)


async def zadatak1() -> None:
    async with aiohttp.ClientSession() as session:
        token, oznake = await prijava_i_kamere(session)
        print(f"Interval: {INTERVAL}, kamere: {', '.join(oznake)}")

        nacini = [
            ("Sekvencijalno", lambda: sekvencijalno(session, token, oznake)),
            ("Konkurentno, najviše 2 aktivna zahtjeva",
             lambda: konkurentno(session, token, oznake, 2)),
            ("Konkurentno, najviše 6 aktivnih zahtjeva",
             lambda: konkurentno(session, token, oznake, 6)),
        ]

        tablica = []
        for naziv, pokreni in nacini:
            pocetak = time.perf_counter()
            rezultati = await pokreni()
            trajanje = time.perf_counter() - pocetak
            tablica.append(ispisi_mjerenje(naziv, trajanje, rezultati))

        print("\n| Način dohvata | Izmjereno trajanje (s) | Broj uspješnih očitanja |")
        print("|---|---|---|")
        for naziv, trajanje, uspjesnih in tablica:
            print(f"| {naziv} | {trajanje:.2f} | {uspjesnih} |")


# ---------------------------------------------------------------------------
# Zadatak 2 – Testiranje konkurentnosti (točke 1–3)
# ---------------------------------------------------------------------------

MAX_POKUSAJA = 3
POCETNO_CEKANJE = 0.5  # s; prije 2. pokušaja 0,5 s, prije 3. 1 s, ...


async def dohvati_s_retry(
    session: aiohttp.ClientSession,
    token: str,
    kamera_id: str,
    scenarij: str = "normalno",
    timeout: float | None = None,
    ispis: bool = True,
    povijest: list | None = None,
) -> tuple[int | None, dict]:
    """Dohvat očitanja s ponovnim pokušajem.

    - 503 ili istek vremena: eksponencijalni backoff (0,5 s, 1 s, ...)
    - 429: čeka onoliko sekundi koliko kaže zaglavlje Retry-After
    Zahtjev se ponavlja s povećanim parametrom pokusaj, najviše MAX_POKUSAJA puta.
    Uspješan (ili drugi neponovljiv) odgovor vraća se odmah.
    Ako je zadana lista povijest, u nju se dodaje status svakog pokušaja
    (None za istek vremena).
    """
    def log(poruka: str) -> None:
        if ispis:
            print(f"  {kamera_id}: {poruka}")

    istek = (None, {"detail": f"istek vremena, neuspjeh nakon {MAX_POKUSAJA} pokušaja"})
    zadnji = istek
    cekanje = 0.0
    for pokusaj in range(1, MAX_POKUSAJA + 1):
        if cekanje:
            log(f"čekam {cekanje:.1f} s prije pokušaja {pokusaj}")
            await asyncio.sleep(cekanje)

        backoff = POCETNO_CEKANJE * 2 ** (pokusaj - 1)  # čekanje prije sljedećeg
        pocetak = time.perf_counter()
        try:
            status, tijelo, retry_after = await zahtjev_ocitanje(
                session, token, kamera_id, scenarij, pokusaj, timeout
            )
        except TimeoutError:
            log(f"pokušaj {pokusaj} -> istek vremena ({time.perf_counter() - pocetak:.2f} s)")
            if povijest is not None:
                povijest.append(None)
            zadnji, cekanje = istek, backoff
            continue

        log(f"pokušaj {pokusaj} -> {status} ({time.perf_counter() - pocetak:.2f} s)")
        if povijest is not None:
            povijest.append(status)

        if status == 503:
            zadnji, cekanje = (status, tijelo), backoff
        elif status == 429:
            zadnji, cekanje = (status, tijelo), float(retry_after or backoff)
        else:
            return status, tijelo

    return zadnji


def ispisi_rezultat(status: int | None, tijelo: dict) -> None:
    if status == 200:
        print(f"  => očitanje: {tijelo['kamera_id']} {tijelo['grad']} {tijelo['ulaz']}, "
              f"vozila: {tijelo['broj_vozila']}")
    else:
        print(f"  => bez očitanja (status {status}): {tijelo.get('detail')}")


async def zadatak2() -> None:
    async with aiohttp.ClientSession() as session:
        token, _ = await prijava_i_kamere(session)

        print("\n2.1 Ručni test scenarija na PU-02")
        for scenarij, pokusaj in [("normalno", 1), ("poteskoce", 1), ("poteskoce", 2)]:
            status, tijelo = await dohvati_ocitanje(session, token, "PU-02", scenarij, pokusaj)
            opis = tijelo.get("detail") if status != 200 else f"vozila: {tijelo['broj_vozila']}"
            print(f"  scenarij={scenarij}, pokusaj={pokusaj} -> {status} ({opis})")

        print("\n2.2 Retry: PU-02, scenarij=poteskoce")
        ispisi_rezultat(*await dohvati_s_retry(session, token, "PU-02", "poteskoce"))

        print("\n2.3 Backoff: RO-02, scenarij=poteskoce, timeout 1 s")
        pocetak = time.perf_counter()
        rezultat = await dohvati_s_retry(session, token, "RO-02", "poteskoce", timeout=1)
        ispisi_rezultat(*rezultat)
        print(f"  ukupno trajanje: {time.perf_counter() - pocetak:.2f} s")


# ---------------------------------------------------------------------------
# Zadatak 2 – točke 4 i 5: 160 konkurentnih zahtjeva
# ---------------------------------------------------------------------------

BROJ_ZAHTJEVA = 160


def nova_sesija_160() -> aiohttp.ClientSession:
    """Zajednička sesija u kojoj svih 160 zahtjeva može biti aktivno (bez semafora)."""
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=BROJ_ZAHTJEVA))


def raspored_kamera(oznake: list[str]) -> list[str]:
    """160 zahtjeva raspoređeno redom po svim kamerama (PU-01, PU-02, ..., PU-01, ...)."""
    return [oznake[i % len(oznake)] for i in range(BROJ_ZAHTJEVA)]


def ispisi_brojac(naslov: str, brojac: Counter) -> None:
    print(naslov)
    for vrijednost, broj in brojac.most_common():
        print(f"    {vrijednost}: {broj}")


async def zadatak2_4() -> None:
    async with nova_sesija_160() as session:
        token, oznake = await prijava_i_kamere(session)
        zahtjevi = raspored_kamera(oznake)
        print(f"\n2.4 Šaljem {len(zahtjevi)} konkurentnih zahtjeva (samo prvi pokušaji, "
              f"scenarij=normalno)...")

        pocetak = time.perf_counter()
        rezultati = await asyncio.gather(
            *(zahtjev_ocitanje(session, token, oznaka) for oznaka in zahtjevi),
            return_exceptions=True,
        )
        trajanje = time.perf_counter() - pocetak

    statusi, retry_after, poruke = Counter(), Counter(), Counter()
    for rezultat in rezultati:
        if isinstance(rezultat, BaseException):
            statusi[type(rezultat).__name__] += 1
            continue
        status, tijelo, ra = rezultat
        statusi[status] += 1
        if status != 200:
            retry_after[ra] += 1
            poruke[tijelo.get("detail")] += 1

    print(f"  trajanje: {trajanje:.2f} s")
    ispisi_brojac("  statusi prvih pokušaja:", statusi)
    if retry_after:
        ispisi_brojac("  Retry-After (odbijeni zahtjevi):", retry_after)
        ispisi_brojac("  poruke (detail) odbijenih zahtjeva:", poruke)
    else:
        print("  svi zahtjevi su uspjeli, nijedan nije odbijen")


async def zadatak2_5() -> None:
    async with nova_sesija_160() as session:
        token, oznake = await prijava_i_kamere(session)
        zahtjevi = raspored_kamera(oznake)
        print(f"\n2.5 Šaljem {len(zahtjevi)} konkurentnih zahtjeva s retryjem "
              f"(429 -> čekanje prema Retry-After)...")

        povijesti = [[] for _ in zahtjevi]
        pocetak = time.perf_counter()
        rezultati = await asyncio.gather(*(
            dohvati_s_retry(session, token, oznaka, ispis=False, povijest=povijest)
            for oznaka, povijest in zip(zahtjevi, povijesti)
        ))
        trajanje = time.perf_counter() - pocetak

    prvi = Counter(p[0] for p in povijesti if p)
    konacni = Counter(status for status, _ in rezultati)
    odbijeni = [i for i, p in enumerate(povijesti) if p and p[0] == 429]
    naknadno_uspjeli = [i for i in odbijeni if rezultati[i][0] == 200]
    pokusaji = Counter(len(p) for p in povijesti)

    print(f"  trajanje: {trajanje:.2f} s")
    ispisi_brojac("  statusi prvih pokušaja:", prvi)
    ispisi_brojac("  konačni statusi:", konacni)
    ispisi_brojac("  broj pokušaja po zahtjevu:", pokusaji)
    print(f"  odbijeno u 1. pokušaju (429): {len(odbijeni)}, "
          f"od toga naknadno uspjelo: {len(naknadno_uspjeli)}")


# ---------------------------------------------------------------------------
# Zadatak 3 – Istodobna očitanja različitih studenata
# ---------------------------------------------------------------------------

async def zadatak3() -> None:
    """Jedan zahtjev za RO-02 (scenarij=poteskoce, timeout 5 s), bez retryja.

    Pokreće se istodobno s kolegama; zahtjev traje ≈ 3 s pa se zahtjevi preklapaju.
    """
    async with aiohttp.ClientSession() as session:
        email, lozinka = procitaj_podatke_za_prijavu()
        token = await prijava(session, email, lozinka)  # prijava unaprijed, prije znaka

        input("\nSpreman. Pritisnite Enter na zajednički znak za početak...")
        print(f"Zahtjev poslan u {time.strftime('%H:%M:%S')}")
        pocetak = time.perf_counter()
        try:
            status, tijelo, retry_after = await zahtjev_ocitanje(
                session, token, "RO-02", "poteskoce", pokusaj=1, timeout=5
            )
        except TimeoutError:
            print(f"Istek vremena nakon {time.perf_counter() - pocetak:.2f} s")
            return

    print(f"Status: {status} ({time.perf_counter() - pocetak:.2f} s)")
    if status == 200:
        print(f"Očitanje: {tijelo['kamera_id']} {tijelo['grad']} {tijelo['ulaz']}, "
              f"vozila: {tijelo['broj_vozila']}")
    else:
        print(f"Retry-After: {retry_after}")
        print(f"detail: {tijelo.get('detail')}")


# ---------------------------------------------------------------------------

ZADACI = {
    "zadatak0": zadatak0,
    "zadatak1": zadatak1,
    "zadatak2": zadatak2,
    "zadatak2_4": zadatak2_4,
    "zadatak2_5": zadatak2_5,
    "zadatak3": zadatak3,
}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in ZADACI:
        sys.exit(f"Upotreba: python klijent.py <{'|'.join(ZADACI)}>")
    asyncio.run(ZADACI[sys.argv[1]]())


if __name__ == "__main__":
    main()
