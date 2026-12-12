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


async def dohvati_ocitanje(
    session: aiohttp.ClientSession,
    token: str,
    kamera_id: str,
    scenarij: str = "normalno",
    pokusaj: int = 1,
) -> tuple[int, dict]:
    """GET /kamere/{kamera_id}/ocitanje – vraća (HTTP status, JSON tijelo)."""
    parametri = {"interval": INTERVAL, "scenarij": scenarij, "pokusaj": pokusaj}
    async with session.get(
        f"{BASE_URL}/kamere/{kamera_id}/ocitanje",
        params=parametri,
        headers=auth_zaglavlje(token),
    ) as odgovor:
        return odgovor.status, await odgovor.json()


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

ZADACI = {
    "zadatak0": zadatak0,
    "zadatak1": zadatak1,
}


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in ZADACI:
        sys.exit(f"Upotreba: python klijent.py <{'|'.join(ZADACI)}>")
    asyncio.run(ZADACI[sys.argv[1]]())


if __name__ == "__main__":
    main()
