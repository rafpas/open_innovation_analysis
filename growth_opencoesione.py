#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import csv
import re
import argparse
from typing import Dict, Tuple, Any, Optional

import pandas as pd
import numpy as np


# === DIZIONARIO (termini OpenAlex / query) ===
BLUE_TERMS = [
    "blue economy", "blue growth", "ocean economy", "marine economy",
    "economia blu", "crescita blu", "crescita del blu",
    "fisheries", "fishing", "aquaculture", "mariculture", "fish farming", "seafood",
    "marine biotechnology", "microalgae", "macroalgae", "seaweed", "algae",
    "offshore wind", "marine renewable energy", "wave energy", "tidal energy", "blue energy",
    "desalination", "seawater desalination",
    "marine spatial planning",
    "blue carbon", "seagrass", "posidonia", "benthic",
    "marine ecology", "marine biodiversity",
    "maritime transport", "shipping",
    "port infrastructure", "shipbuilding", "ship repair", "naval architecture",
    "boatbuilding", "yacht*",
    "coastal management", "coastal erosion", "shoreline", "coastal zone",
    "coastal tourism", "marine tourism", "nautical tourism", "cruise tourism",
    "microplastic*", "marine littering", "marine pollution",
    "port",
]
BLUE_TERMS_IT = [
    r"\beconomia del mare\b",
    r"\beconomia blu\b",
    r"\bittic\w*\b",
    r"\bpesca\b",
    r"\bacquacoltur\w*\b",
    r"\bport\w*\b",
    r"\bmarin\w*\b",
    r"\bcostier\w*\b",
    r"\berosione costier\w*\b",
    r"\bdifesa della costa\b",
    r"\bcantieristic\w*\b",
    r"\bnautic\w*\b",
    r"\beolico offshore\b",
    r"\bbiotecnolog\w* marine\b",
]

BLUE_RX = re.compile("|".join(BLUE_TERMS_IT), re.IGNORECASE)

def compile_blue_regex(terms) -> re.Pattern:
    """
    Compila un'unica regex OR con:
    - match case-insensitive
    - supporto wildcard finale '*' (prefisso: yacht* -> yacht, yachts, yachting...)
    - per parole singole usa word-boundary per ridurre falsi positivi
    """
    pats = []
    for term in terms:
        t = term.strip().lower()
        if t.endswith("*"):
            base = re.escape(t[:-1])
            pats.append(rf"\b{base}\w*\b")
        else:
            esc = re.escape(t).replace(r"\ ", r"\s+")
            if re.match(r"^[a-z0-9_]+$", t):
                pats.append(rf"\b{esc}\b")
            else:
                # frase multi-parola: lasciamo la boundary implicita nella frase
                pats.append(esc)

    return re.compile("|".join(f"(?:{p})" for p in pats), flags=re.IGNORECASE)


#BLUE_RX = compile_blue_regex(BLUE_TERMS)


def parse_region_code(raw: Any) -> Optional[str]:
    """
    Normalizza COD_REGIONE:
    - estrae cifre
    - zfill a 3 (es. 10 -> '010')
    - filtra solo regioni italiane 1..20
    """
    if raw is None:
        return None
    s = str(raw).strip()
    digits = re.sub(r"\D", "", s)
    if not digits:
        return None

    digits = digits.zfill(3)
    try:
        n = int(digits)
    except ValueError:
        return None

    if not (1 <= n <= 20):
        return None
    return digits


def parse_amount(raw: Any) -> float:
    """
    Parsing importi in formato italiano:
    - rimuove spazi e simboli €
    - rimuove separatori migliaia '.'
    - converte decimali ',' -> '.'
    """
    if raw is None:
        return 0.0
    s = str(raw).strip()
    if not s:
        return 0.0

    s = re.sub(r"[€\s]", "", s)
    s = s.replace(".", "")
    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def compute_stats(
    csv_path: str,
    amount_col_preference=("OC_FINANZ_TOT_PUB_NETTO", "FINANZ_TOTALE_PUBBLICO", "OC_COSTO_COESIONE"),
    deduplicate: bool = True,
) -> Tuple[pd.DataFrame, Dict[str, Any], str]:
    """
    Legge il CSV OpenCoesione e calcola:
    - stats per regione (COD_REGIONE)
    - totali Italia
    - quote e indici di specializzazione (LQ) su finanziamenti e su numero progetti
    """
    # utf-8-sig rimuove automaticamente l'eventuale BOM iniziale nel CSV
    with open(csv_path, "r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=";", quotechar='"', skipinitialspace=True)

        raw_header = next(reader)
        header = [re.sub(r"\s+", " ", h.replace("\ufeff", "").strip().strip('"')) for h in raw_header]
        idx = {name: i for i, name in enumerate(header)}

        # colonne necessarie
        required = ["COD_LOCALE_PROGETTO", "COD_REGIONE", "DEN_REGIONE"]
        for col in required:
            if col not in idx:
                raise ValueError(f"Colonna obbligatoria mancante: {col}")

        # colonne per testo Blue
        title_col = "OC_TITOLO_PROGETTO" if "OC_TITOLO_PROGETTO" in idx else None
        syn_col = "OC_SINTESI_PROGETTO" if "OC_SINTESI_PROGETTO" in idx else None

        # colonna importo
        amount_col = None
        for c in amount_col_preference:
            if c in idx:
                amount_col = c
                break
        if amount_col is None:
            raise ValueError(
                f"Nessuna colonna importo trovata. Cercavo una tra: {amount_col_preference}"
            )

        seen = set()
        agg: Dict[str, Dict[str, Any]] = {}
        italy = dict(
            progetti_totali=0,
            finanziamenti_totali=0.0,
            progetti_blue=0,
            finanziamenti_blue=0.0,
        )

        for r in reader:
            if not r or all(not x.strip() for x in r):
                continue

            # riallinea eventuali righe con lunghezza diversa
            if len(r) != len(header):
                r = (r + [""] * (len(header) - len(r)))[: len(header)]

            project_id = str(r[idx["COD_LOCALE_PROGETTO"]]).strip()
            if deduplicate:
                if project_id in seen:
                    continue
                seen.add(project_id)

            reg_code = parse_region_code(r[idx["COD_REGIONE"]])
            if reg_code is None:
                continue

            reg_name = str(r[idx["DEN_REGIONE"]]).strip()
            amount = parse_amount(r[idx[amount_col]])

            text_parts = []
            if title_col:
                text_parts.append(str(r[idx[title_col]]))
            if syn_col:
                text_parts.append(str(r[idx[syn_col]]))
            text = " ".join(text_parts)

            is_blue = bool(BLUE_RX.search(text))

            if reg_code not in agg:
                agg[reg_code] = dict(
                    COD_REGIONE=reg_code,
                    DEN_REGIONE=reg_name,
                    progetti_totali=0,
                    finanziamenti_totali=0.0,
                    progetti_blue=0,
                    finanziamenti_blue=0.0,
                )

            a = agg[reg_code]
            a["progetti_totali"] += 1
            a["finanziamenti_totali"] += amount
            if is_blue:
                a["progetti_blue"] += 1
                a["finanziamenti_blue"] += amount

            # Totali Italia (coerenti con il filtro regioni)
            italy["progetti_totali"] += 1
            italy["finanziamenti_totali"] += amount
            if is_blue:
                italy["progetti_blue"] += 1
                italy["finanziamenti_blue"] += amount

    out = pd.DataFrame(list(agg.values())).sort_values("COD_REGIONE")

    # Quote Italia (base per LQ)
    it_blue_share_fin = (
        italy["finanziamenti_blue"] / italy["finanziamenti_totali"]
        if italy["finanziamenti_totali"]
        else 0.0
    )
    it_blue_share_prj = (
        italy["progetti_blue"] / italy["progetti_totali"] if italy["progetti_totali"] else 0.0
    )

    # Quote regione + LQ
    out["quota_blue_fin"] = out["finanziamenti_blue"] / out["finanziamenti_totali"].replace({0: np.nan})
    out["quota_blue_prj"] = out["progetti_blue"] / out["progetti_totali"].replace({0: np.nan})

    # Location Quotient (specializzazione)
    out["indice_specializzazione_blue_fin"] = out["quota_blue_fin"] / (it_blue_share_fin if it_blue_share_fin else np.nan)
    out["indice_specializzazione_blue_prj"] = out["quota_blue_prj"] / (it_blue_share_prj if it_blue_share_prj else np.nan)

    return out, italy, amount_col


def main():
    ap = argparse.ArgumentParser(description="Blue Growth su CSV OpenCoesione (per regione + totale Italia).")
    ap.add_argument("--csv", required=True, help="Percorso al file CSV OpenCoesione")
    ap.add_argument("--out", default="blue_growth_by_region.csv", help="Output CSV con statistiche per regione")
    ap.add_argument("--no-dedupe", action="store_true", help="Non deduplicare per COD_LOCALE_PROGETTO")
    ap.add_argument("--focus-puglia", action="store_true", help="Stampa anche focus Puglia (COD_REGIONE=016)")
    args = ap.parse_args()

    table, italy, amount_col = compute_stats(args.csv, deduplicate=not args.no_dedupe)

    # Ordino per specializzazione Blue su finanziamenti (decrescente)
    table_sorted = table.sort_values("indice_specializzazione_blue_fin", ascending=False)

    # Salva output
    table_sorted.to_csv(args.out, index=False, encoding="utf-8")

    # Stampa riepilogo Italia
    it_share_fin = (italy["finanziamenti_blue"] / italy["finanziamenti_totali"]) if italy["finanziamenti_totali"] else 0.0
    it_share_prj = (italy["progetti_blue"] / italy["progetti_totali"]) if italy["progetti_totali"] else 0.0

    print("\n=== PARAMETRI ===")
    print(f"CSV: {args.csv}")
    print(f"Colonna importo usata: {amount_col}")

    print("\n=== TOTALE ITALIA ===")
    print(f"Progetti: {italy['progetti_totali']}")
    print(f"Finanziamenti totali (€): {italy['finanziamenti_totali']:.2f}")
    print(f"Progetti Blue: {italy['progetti_blue']}")
    print(f"Finanziamenti Blue (€): {italy['finanziamenti_blue']:.2f}")
    print(f"Quota Blue su €: {it_share_fin:.4%}")
    print(f"Quota Blue su # progetti: {it_share_prj:.4%}")

    # Stampa top righe tabella
    print("\n=== PRIME 10 REGIONI (ordinate per specializzazione BLUE su €) ===")
    cols = [
        "COD_REGIONE", "DEN_REGIONE",
        "progetti_totali", "finanziamenti_totali",
        "progetti_blue", "finanziamenti_blue",
        "quota_blue_fin", "indice_specializzazione_blue_fin",
    ]
    print(table_sorted[cols].head(10).to_string(index=False))

    if args.focus_puglia:
        puglia = table[table["COD_REGIONE"] == "016"]
        print("\n=== FOCUS PUGLIA (COD_REGIONE=016) ===")
        if puglia.empty:
            print("Nessun record per Puglia nel file (dopo il filtro sui codici regione).")
        else:
            print(puglia[cols + ["quota_blue_prj", "indice_specializzazione_blue_prj"]].to_string(index=False))

    print(f"\nOutput salvato in: {args.out}\n")


if __name__ == "__main__":
    main()
