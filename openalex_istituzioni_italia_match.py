#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Estrae tutte le istituzioni italiane da OpenAlex e le incrocia con:
- Wikipedia: Lista delle università in Italia
- CINECA/LoginMIUR: istituti autorizzati
- PDF IRCCS (MUR)

Output:
- openalex_italy_institutions_enriched.csv
- source_lists_debug.xlsx (opzionale, se openpyxl è installato)

Dipendenze:
    pip install requests pandas beautifulsoup4 rapidfuzz unidecode pdfplumber lxml openpyxl

Note:
- OpenAlex restituisce city/region nell'oggetto geo quando disponibili.
- Il parsing del PDF IRCCS è euristico (può richiedere piccole rifiniture se il PDF cambia layout).
- Il sito CINECA può essere fragile (anti-bot / HTML variabile). Lo script include fallback.
"""

from __future__ import annotations

import re
import time
import json
import math
import unicodedata
from dataclasses import dataclass
from typing import Iterable, List, Dict, Optional, Tuple, Set

import requests
import pandas as pd
from bs4 import BeautifulSoup
import pdfplumber
from rapidfuzz import fuzz, process
from unidecode import unidecode

# =========================
# Config
# =========================

OPENALEX_BASE = "https://api.openalex.org/institutions"
WIKI_UNI_URL = "https://it.wikipedia.org/wiki/Lista_delle_universit%C3%A0_in_Italia"
CINECA_AUT_URL = "https://loginmiur.cineca.it/elencoistituti/front.php/autorizzati.html"
IRCCS_PDF_URL = (
    "https://www.mur.gov.it/sites/default/files/2023-08/"
    "Decreto%20Direttoriale%20n.%201236%20Allegato%202%20_%20Elenco%20IRCCS%20-%20"
    "Istituti%20di%20Ricovero%20e%20Cura%20a%20Carattere%20Scientifico%20-%20IRCCS.pdf"
)

# Metti una mail reale per usare il "polite pool" OpenAlex (consigliato)
OPENALEX_MAILTO = None  # es. "tuamail@dominio.it"

REQUEST_TIMEOUT = 45
SLEEP_BETWEEN_CALLS = 0.15

# Soglie fuzzy matching
THRESH_HIGH = 95
THRESH_MED = 88
THRESH_LOW_WITH_CITY = 82


# =========================
# Utils
# =========================

def http_get(url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
    h = {
        "User-Agent": "Mozilla/5.0 (compatible; OpenAlex-Italy-Institutions-Matcher/1.0)"
    }
    if headers:
        h.update(headers)
    r = requests.get(url, params=params, headers=h, timeout=REQUEST_TIMEOUT)
    r.raise_for_status()
    return r


def normalize_text(s: Optional[str]) -> str:
    if s is None:
        return ""
    s = str(s).strip().lower()
    s = unidecode(s)
    s = s.replace("&", " e ")
    s = re.sub(r"\buniversita['` ]?\b", "universita ", s)
    s = re.sub(r"\buniversit[aà]\b", "universita", s)
    s = re.sub(r"\bpolitecnico di\b", "politecnico ", s)
    s = re.sub(r"\bdegli?\b|\bdelle?\b|\bdei\b|\bdi\b|\bdel\b|\bdella\b|\bdello\b", " ", s)
    s = re.sub(r"\birccs\b", " ", s)
    s = re.sub(r"\bistituto\b", " ", s)
    s = re.sub(r"\bfondazione\b", " ", s)
    s = re.sub(r"\bazienda ospedalier[ao]\b", " ", s)
    s = re.sub(r"\bospedale\b", " ", s)
    s = re.sub(r"\bpoliclinico\b", " ", s)
    s = re.sub(r"\buniversitario\b", " ", s)
    s = re.sub(r"\bcareggi\b", "careggi", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def normalize_city(s: Optional[str]) -> str:
    if not s:
        return ""
    s = unidecode(str(s).lower().strip())
    s = s.replace("roma capitale", "roma")
    s = re.sub(r"\([^)]*\)", "", s)  # rimuove province tra parentesi
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def split_name_city_from_dash(text: str) -> Tuple[str, Optional[str]]:
    # es. "Istituto Tumori Giovanni Paolo II - Bari"
    parts = re.split(r"\s+-\s+", text, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return text.strip(), None


def dedupe_keep_best(df: pd.DataFrame, key_cols: List[str], score_col: Optional[str] = None) -> pd.DataFrame:
    if df.empty:
        return df
    if score_col and score_col in df.columns:
        df = df.sort_values(score_col, ascending=False)
    return df.drop_duplicates(subset=key_cols, keep="first").reset_index(drop=True)


# =========================
# OpenAlex
# =========================

def fetch_openalex_italian_institutions() -> pd.DataFrame:
    """
    Scarica tutte le institutions con country_code=IT usando cursor pagination.
    """
    rows = []
    cursor = "*"

    while True:
        params = {
            "filter": "country_code:it",
            "per-page": 200,
            "cursor": cursor,
        }
        if OPENALEX_MAILTO:
            params["mailto"] = OPENALEX_MAILTO

        resp = http_get(OPENALEX_BASE, params=params)
        data = resp.json()

        results = data.get("results", [])
        for inst in results:
            geo = inst.get("geo") or {}
            ids = inst.get("ids") or {}
            rows.append({
                "openalex_id": inst.get("id"),
                "display_name": inst.get("display_name"),
                "display_name_norm": normalize_text(inst.get("display_name")),
                "country_code": inst.get("country_code"),
                "country": geo.get("country") or inst.get("country_code"),
                "city": geo.get("city"),
                "city_norm": normalize_city(geo.get("city")),
                "region": geo.get("region"),
                "latitude": geo.get("latitude"),
                "longitude": geo.get("longitude"),
                "ror": inst.get("ror"),
                "homepage_url": inst.get("homepage_url"),
                "type": inst.get("type"),
                "works_count": inst.get("works_count"),
                "cited_by_count": inst.get("cited_by_count"),
                "wikidata": ids.get("wikidata"),
                "wikipedia": ids.get("wikipedia"),
            })

        next_cursor = (data.get("meta") or {}).get("next_cursor")
        print(f"[OpenAlex] raccolte {len(rows)} istituzioni... cursor={cursor}")

        if not next_cursor or next_cursor == cursor:
            break

        cursor = next_cursor
        time.sleep(SLEEP_BETWEEN_CALLS)

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["country_code"].fillna("").str.upper().eq("IT")].copy()
    return df.reset_index(drop=True)


# =========================
# Source list: Wikipedia università
# =========================

def extract_universities_from_wikipedia() -> pd.DataFrame:
    """
    Tenta di leggere le tabelle dalla pagina Wikipedia.
    Se la struttura cambia, fa fallback a parsing link testuale.
    """
    try:
        tables = pd.read_html(WIKI_UNI_URL)
    except Exception as e:
        print(f"[Wiki] read_html fallita: {e}")
        tables = []

    all_names = []
    for t in tables:
        # Cerca colonne plausibili
        cols_lower = [str(c).lower() for c in t.columns]
        for c in t.columns:
            c_l = str(c).lower()
            if any(k in c_l for k in ["universit", "denominazione", "nome"]):
                series = t[c].dropna().astype(str)
                for v in series:
                    v = re.sub(r"\[\d+\]", "", v).strip()
                    if "universit" in v.lower() or "politecnico" in v.lower() or "scuola superiore" in v.lower():
                        all_names.append(v)

    # Fallback: parse HTML links
    if len(all_names) < 20:
        print("[Wiki] Fallback parsing HTML...")
        html = http_get(WIKI_UNI_URL).text
        soup = BeautifulSoup(html, "lxml")
        for a in soup.select("a"):
            txt = a.get_text(" ", strip=True)
            if not txt:
                continue
            low = txt.lower()
            if any(k in low for k in ["università", "universita", "politecnico", "scuola superiore"]):
                all_names.append(txt)

    # Clean + dedupe
    names = []
    for n in all_names:
        n = re.sub(r"\s+", " ", n).strip()
        # filtri rumore
        if len(n) < 5:
            continue
        if n.lower() in {"università", "universita"}:
            continue
        names.append(n)

    df = pd.DataFrame({"source_name": sorted(set(names))})
    df["source_name_norm"] = df["source_name"].map(normalize_text)
    df["source_type"] = "universita_wikipedia"
    return dedupe_keep_best(df, ["source_name_norm"])


# =========================
# Source list: CINECA / LoginMIUR
# =========================

def extract_cineca_authorized_institutes() -> pd.DataFrame:
    """
    Parsing della pagina istituti autorizzati CINECA.
    La pagina può cambiare o bloccare bot: ci sono fallback (read_html + soup).
    """
    names = set()

    # Tentativo 1: pandas.read_html
    try:
        tables = pd.read_html(CINECA_AUT_URL)
        for t in tables:
            for c in t.columns:
                vals = t[c].dropna().astype(str).tolist()
                for v in vals:
                    vv = re.sub(r"\s+", " ", v).strip()
                    if len(vv) > 4 and any(ch.isalpha() for ch in vv):
                        # euristica: nome istituto
                        if any(k in vv.lower() for k in [
                            "universit", "istituto", "consiglio", "fondazione", "ospedale",
                            "politecnico", "scuola", "centro", "ente", "irccs", "cnr", "infn"
                        ]):
                            names.add(vv)
    except Exception as e:
        print(f"[CINECA] read_html fallita: {e}")

    # Tentativo 2: BeautifulSoup
    try:
        html = http_get(CINECA_AUT_URL).text
        soup = BeautifulSoup(html, "lxml")

        # tabelle
        for tr in soup.select("tr"):
            txt = tr.get_text(" ", strip=True)
            txt = re.sub(r"\s+", " ", txt)
            if len(txt) < 5:
                continue
            if any(k in txt.lower() for k in [
                "universit", "istituto", "consiglio", "fondazione", "ospedale",
                "politecnico", "scuola", "centro", "ente", "irccs", "cnr", "infn"
            ]):
                names.add(txt)

        # link / liste
        for el in soup.select("td, li, a, div"):
            txt = el.get_text(" ", strip=True)
            txt = re.sub(r"\s+", " ", txt)
            if 5 <= len(txt) <= 220 and any(k in txt.lower() for k in [
                "universit", "istituto", "consiglio", "fondazione", "ospedale",
                "politecnico", "scuola", "centro", "ente", "irccs", "cnr", "infn"
            ]):
                names.add(txt)
    except Exception as e:
        print(f"[CINECA] HTML parsing fallita: {e}")

    cleaned = []
    for n in names:
        n = re.sub(r"\b(verbale|decreto|gazzetta)\b.*$", "", n, flags=re.I).strip()
        n = re.sub(r"\s+", " ", n).strip(" -–;:,")
        if len(n) < 6:
            continue
        # elimina righe manifestamente non nomi
        if n.lower().startswith(("home", "normativa", "area riservata", "cerca")):
            continue
        cleaned.append(n)

    df = pd.DataFrame({"source_name": sorted(set(cleaned))})
    if df.empty:
        # fallback esplicito per non rompere la pipeline
        df = pd.DataFrame(columns=["source_name"])
    df["source_name_norm"] = df["source_name"].map(normalize_text)
    df["source_type"] = "enti_ricerca_cineca_autorizzati"
    return dedupe_keep_best(df, ["source_name_norm"])


# =========================
# Source list: IRCCS PDF
# =========================

def extract_irccs_from_pdf(url: str = IRCCS_PDF_URL) -> pd.DataFrame:
    """
    Parsing euristico del PDF IRCCS.
    Strategia:
    - scarica il PDF
    - estrae testo per pagina
    - intercetta blocchi con pattern '... - Città'
    - classifica se pubblico/privato in base alla sezione
    """
    pdf_bytes = http_get(url).content
    names = []
    current_section = None  # "pubblico" / "privato"

    with pdfplumber.open(io_bytes := _bytes_to_buffer(pdf_bytes)) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
            lines = [ln for ln in lines if ln]

            joined = "\n".join(lines)
            if re.search(r"IRCCS\s+pubblici", joined, flags=re.I):
                current_section = "IRCCS_pubblico"
            if re.search(r"IRCCS\s+privati", joined, flags=re.I):
                current_section = "IRCCS_privato"

            # euristica: linee che somigliano a "Nome istituto - Città"
            for ln in lines:
                # ignora righe di intestazione/tabella
                if any(k in ln.lower() for k in [
                    "decreto", "verbale", "gazzetta ufficiale", "stato procedimento",
                    "data site visit", "area di ricerca", "elenco irccs",
                    "01/08/23", "http://", "https://"
                ]):
                    continue

                # cattura stringhe tipo "... - Milano" o "... - Castellana Grotte (BA)"
                if " - " in ln and len(ln) >= 12:
                    left, right = split_name_city_from_dash(ln)
                    if not left or not right:
                        continue
                    # il "right" deve somigliare a città
                    if len(right) <= 40 and re.search(r"[A-Za-zÀ-ÿ]", right):
                        # filtri anti-rumore
                        if len(left) < 5:
                            continue
                        if left.lower().startswith(("verbale", "decreto")):
                            continue
                        names.append({
                            "source_name": left.strip(),
                            "source_city": right.strip(),
                            "source_name_norm": normalize_text(left),
                            "source_city_norm": normalize_city(right),
                            "source_type": current_section or "IRCCS_non_classificato",
                            "source_raw_line": ln,
                            "pdf_page": page_num,
                        })

    df = pd.DataFrame(names)
    if df.empty:
        return pd.DataFrame(columns=[
            "source_name", "source_city", "source_name_norm", "source_city_norm",
            "source_type", "source_raw_line", "pdf_page"
        ])

    # pulizia extra
    for c in ["source_name", "source_city"]:
        df[c] = df[c].astype(str).str.replace(r"\s+", " ", regex=True).str.strip()

    # elimina righe false-positive
    bad_prefix = ("verbale", "decreto", "gazzetta", "n.")
    df["source_name"].fillna("").str.lower().str.startswith(bad_prefix)
    df = df[df["source_name"].str.len() >= 5].copy()

    df = dedupe_keep_best(df, ["source_name_norm", "source_city_norm"])
    return df.reset_index(drop=True)


def _bytes_to_buffer(b: bytes):
    from io import BytesIO
    return BytesIO(b)


# =========================
# Matching
# =========================

@dataclass
class MatchResult:
    matched: bool
    source_name: Optional[str]
    source_type: Optional[str]
    match_score: float
    match_method: Optional[str]
    source_city: Optional[str] = None


def best_match_one(
    openalex_name: str,
    openalex_city: str,
    source_df: pd.DataFrame,
    source_name_col: str = "source_name",
    source_name_norm_col: str = "source_name_norm",
    source_city_norm_col: Optional[str] = "source_city_norm",
    source_type_col: str = "source_type",
) -> MatchResult:
    if source_df.empty:
        return MatchResult(False, None, None, 0.0, None)

    qn = normalize_text(openalex_name)
    qc = normalize_city(openalex_city)

    choices = source_df[source_name_norm_col].fillna("").tolist()
    if not choices:
        return MatchResult(False, None, None, 0.0, None)

    # Top 5 candidati fuzzy sul nome
    cands = process.extract(
        qn,
        choices,
        scorer=fuzz.token_set_ratio,
        limit=5
    )

    best = None
    for cand_norm, score, idx in cands:
        row = source_df.iloc[idx]
        row_city = normalize_city(row.get(source_city_norm_col, "")) if source_city_norm_col and source_city_norm_col in source_df.columns else ""
        final_score = float(score)
        method = "name_fuzzy"

        # boost/penalty su città se disponibile su sorgente e OpenAlex
        if qc and row_city:
            if qc == row_city:
                final_score += 8
                method = "name+city"
            elif qc in row_city or row_city in qc:
                final_score += 4
                method = "name+city_partial"
            else:
                final_score -= 5
                method = "name_city_conflict"

        if best is None or final_score > best["final_score"]:
            best = {
                "row": row,
                "raw_score": float(score),
                "final_score": float(final_score),
                "method": method
            }

    if best is None:
        return MatchResult(False, None, None, 0.0, None)

    b = best["row"]
    fs = best["final_score"]

    # regole accettazione
    accept = False
    if fs >= THRESH_HIGH:
        accept = True
    elif fs >= THRESH_MED:
        accept = True
    elif fs >= THRESH_LOW_WITH_CITY and best["method"].startswith("name+city"):
        accept = True

    if not accept:
        return MatchResult(False, None, None, fs, best["method"])

    return MatchResult(
        matched=True,
        source_name=b.get(source_name_col),
        source_type=b.get(source_type_col),
        match_score=fs,
        match_method=best["method"],
        source_city=b.get("source_city") if "source_city" in b.index else None,
    )


def apply_matches(openalex_df: pd.DataFrame, source_df: pd.DataFrame, prefix: str) -> pd.DataFrame:
    out = openalex_df.copy()
    matched_flags = []
    matched_names = []
    matched_types = []
    matched_scores = []
    matched_methods = []
    matched_cities = []

    for _, r in out.iterrows():
        res = best_match_one(
            openalex_name=r.get("display_name", ""),
            openalex_city=r.get("city", "") or "",
            source_df=source_df
        )
        matched_flags.append(res.matched)
        matched_names.append(res.source_name)
        matched_types.append(res.source_type)
        matched_scores.append(res.match_score)
        matched_methods.append(res.match_method)
        matched_cities.append(res.source_city)

    out[f"{prefix}_matched"] = matched_flags
    out[f"{prefix}_source_name"] = matched_names
    out[f"{prefix}_source_type"] = matched_types
    out[f"{prefix}_match_score"] = matched_scores
    out[f"{prefix}_match_method"] = matched_methods
    out[f"{prefix}_source_city"] = matched_cities
    return out


# =========================
# Main
# =========================

def main():
    print("== 1) OpenAlex: scarico istituzioni italiane ==")
    oa = fetch_openalex_italian_institutions()
    print(f"OpenAlex istituzioni IT: {len(oa)}")

    print("\n== 2) Wikipedia: università ==")
    wiki_uni = extract_universities_from_wikipedia()
    print(f"Università (Wikipedia) estratte: {len(wiki_uni)}")

    print("\n== 3) CINECA/LoginMIUR: istituti autorizzati ==")
    cineca = extract_cineca_authorized_institutes()
    print(f"Istituti autorizzati (CINECA) estratti: {len(cineca)}")

    print("\n== 4) IRCCS PDF (MUR) ==")
    irccs = extract_irccs_from_pdf()
    print(f"IRCCS estratti da PDF: {len(irccs)}")

    print("\n== 5) Matching ==")
    df = oa.copy()

    df = apply_matches(df, wiki_uni, "wiki_uni")
    df = apply_matches(df, cineca, "cineca")
    df = apply_matches(df, irccs, "irccs")

    # Flag sintetici
    df["is_university_listed"] = df["wiki_uni_matched"].fillna(False)
    df["is_cineca_authorized"] = df["cineca_matched"].fillna(False)
    df["is_irccs"] = df["irccs_matched"].fillna(False)

    df["matched_any"] = df[["is_university_listed", "is_cineca_authorized", "is_irccs"]].any(axis=1)

    # Categoria aggregata
    def cats(row):
        c = []
        if row["is_university_listed"]:
            c.append("universita")
        if row["is_cineca_authorized"]:
            c.append("ente_ricerca_autorizzato_cineca")
        if row["is_irccs"]:
            c.append("irccs")
        return "|".join(c) if c else ""

    df["matched_categories"] = df.apply(cats, axis=1)

    # ordinamento utile
    sort_cols = [c for c in ["matched_any", "works_count", "display_name"] if c in df.columns]
    if "matched_any" in df.columns:
        df = df.sort_values(["matched_any", "works_count"], ascending=[False, False], na_position="last")
    else:
        df = df.sort_values(["works_count"], ascending=[False], na_position="last")

    out_csv = "openalex_italy_institutions_enriched.csv"
    df.to_csv(out_csv, index=False, encoding="utf-8")
    print(f"\n✅ Salvato: {out_csv}")

    # Debug sources su Excel (opzionale)
    try:
        with pd.ExcelWriter("source_lists_debug.xlsx", engine="openpyxl") as xw:
            wiki_uni.to_excel(xw, index=False, sheet_name="wiki_universita")
            cineca.to_excel(xw, index=False, sheet_name="cineca_autorizzati")
            irccs.to_excel(xw, index=False, sheet_name="irccs_pdf")
            df.head(5000).to_excel(xw, index=False, sheet_name="sample_output")
        print("✅ Salvato: source_lists_debug.xlsx")
    except Exception as e:
        print(f"(Excel debug non creato: {e})")

    # Report rapido
    print("\n== Report rapido ==")
    print(f"Tot OpenAlex IT: {len(df)}")
    print(f"Match università: {int(df['is_university_listed'].sum())}")
    print(f"Match CINECA:    {int(df['is_cineca_authorized'].sum())}")
    print(f"Match IRCCS:     {int(df['is_irccs'].sum())}")
    print(f"Match qualsiasi: {int(df['matched_any'].sum())}")

    # esempi con regione/città mancanti
    missing_geo = df[df["city"].isna() | df["region"].isna()]
    if not missing_geo.empty:
        print(f"\nIstituzioni con geo incompleto (city o region mancanti): {len(missing_geo)}")
        print(missing_geo[["openalex_id", "display_name", "city", "region"]].head(20).to_string(index=False))


if __name__ == "__main__":
    main()