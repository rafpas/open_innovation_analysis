#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import re
from typing import Any, Optional, Dict, Tuple

import pandas as pd
import numpy as np


# =========================
# MAPPING REGIONI -> CODICE
# =========================
REGION_CODE = {
    "PIEMONTE": "001",
    "VALLE D'AOSTA": "002",
    "VALLE D’AOSTA": "002",
    "LOMBARDIA": "003",
    "TRENTINO-ALTO ADIGE": "004",
    "TRENTINO ALTO ADIGE": "004",
    "VENETO": "005",
    "FRIULI-VENEZIA GIULIA": "006",
    "LIGURIA": "007",
    "EMILIA-ROMAGNA": "008",
    "EMILIA ROMAGNA": "008",
    "TOSCANA": "009",
    "UMBRIA": "010",
    "MARCHE": "011",
    "LAZIO": "012",
    "ABRUZZO": "013",
    "MOLISE": "014",
    "CAMPANIA": "015",
    "PUGLIA": "016",
    "BASILICATA": "017",
    "CALABRIA": "018",
    "SICILIA": "019",
    "SARDEGNA": "020",
}


def norm_region_name(x: Any) -> str:
    if x is None:
        return ""
    s = str(x).strip().upper().replace("’", "'")
    s = re.sub(r"\s+", " ", s)
    return s


# =========================
# BLUE DICTIONARY + EXCLUSIONI
# =========================

CORE_PATTERNS = [
    r"\bblue\s+growth\b",
    r"\bblue\s+economy\b",
    r"\beconomia\s+blu\b",
    r"\bcrescita\s+blu\b",
    r"\beconomia\s+del\s+mare\b",
    r"\bocean\s+economy\b",
    r"\bmarine\s+economy\b",

    r"\bfisher\w*\b",
    r"\bfish\w*\b",
    r"\baquaculture\b",
    r"\bmariculture\b",
    r"\bseafood\b",
    r"\bpesca\b",
    r"\bittic\w*\b",
    r"\bacquacoltur\w*\b",
    r"\bmaricoltur\w*\b",
    r"\bmitilicoltur\w*\b",
    r"\bmolluschicoltur\w*\b",

    r"\bport\w*\b",
    r"\bshipping\b",
    r"\bmaritime\b",
    r"\bnaval\b",
    r"\bshipbuild\w*\b",
    r"\bcantieristic\w*\b",
    r"\bnautic\w*\b",
    r"\byacht\w*\b",

    r"\boffshore\s+wind\b",
    r"\beolic\w*\s+offshore\b",
    r"\bwave\s+energy\b",
    r"\btidal\s+energy\b",
    r"\bmarine\s+renewable\b",
    r"\bblue\s+energy\b",

    r"\bmarine\s+biotech\w*\b",
    r"\bbiotecnolog\w*\s+marin\w*\b",
    r"\bmicroalg\w*\b",
    r"\bmacroalg\w*\b",
    r"\bseaweed\b",
    r"\balga\w*\b",
    r"\bdesalin\w*\b",
    r"\bseawater\s+desalin\w*\b",
]

EXTENDED_PATTERNS = [
    r"\bcoast\w*\b",
    r"\bcostier\w*\b",
    r"\bshoreline\b",
    r"\bcoastal\s+erosion\b",
    r"\berosion\w*\s+costier\w*\b",
    r"\bdifesa\s+della\s+costa\b",
    r"\bripasciment\w*\b",
    r"\badapt\w*\b.*\bcoast\w*\b",
    r"\badattament\w*\s+climatic\w*\b.*\bcostier\w*\b",

    r"\bmarine\s+ecolog\w*\b",
    r"\bmarine\s+biodivers\w*\b",
    r"\becosistem\w*\s+marin\w*\b",
    r"\bbiodiversit\w*\s+marin\w*\b",
    r"\bare\w*\s+marin\w*\s+protett\w*\b",
    r"\bposidoni\w*\b",
    r"\bseagrass\b",
    r"\bblue\s+carbon\b",
    r"\bcarbonio\s+blu\b",

    r"\bmicroplastic\w*\b",
    r"\bmarine\s+litter\w*\b",
    r"\bmarine\s+pollution\b",
    r"\binquinament\w*\s+marin\w*\b",
]

CORE_RX = re.compile("|".join(f"(?:{p})" for p in CORE_PATTERNS), flags=re.IGNORECASE)
EXT_RX = re.compile("|".join(f"(?:{p})" for p in EXTENDED_PATTERNS), flags=re.IGNORECASE)

NEGATIVE_PATTERNS = [
    r"\bidropotabil\w*\b",
    r"\bacqua\s+potabil\w*\b",
    r"\bpotabilizzazion\w*\b",
    r"\badduttric\w*\b",
    r"\bacquedott\w*\b",
    r"\birrig\w*\b",
    r"\bserbato\w*\b",
    r"\binvas\w*\b",
    r"\bdig\w*\b",
]
NEG_RX = re.compile("|".join(f"(?:{p})" for p in NEGATIVE_PATTERNS), flags=re.IGNORECASE)

BLUE_WATER_CONTEXT = re.compile(
    r"(desalin\w*|seawater|mare\b|marin\w*|costier\w*|coast\w*|litor\w*|"
    r"wastewater|sewage|treatment\s+plant|depur\w*|reflui|fognatur\w*|collettor\w*|"
    r"balneazion\w*|bathing\s+water)",
    flags=re.IGNORECASE
)


def blue_score_and_class(text: str) -> Tuple[int, int, int, int, str]:
    """
    Ritorna:
    - score totale
    - hit_core (0/1)
    - hit_extended (0/1)
    - hit_bonus (0..3)
    - blue_class: NON_BLUE / CORE / EXTENDED / MIXED
    """
    t = (text or "").lower()

    # esclusione rumore idrico inland
    if NEG_RX.search(t) and not BLUE_WATER_CONTEXT.search(t):
        return 0, 0, 0, 0, "NON_BLUE"

    hit_core = 1 if CORE_RX.search(t) else 0
    hit_ext = 1 if EXT_RX.search(t) else 0
    bonus = 0

    def has(p): return bool(re.search(p, t, flags=re.IGNORECASE))

    if has(r"\bport\w*\b") and has(r"\b(logistic\w*|infrastruttur\w*|terminal|intermodal\w*)\b"):
        bonus += 1
    if has(r"\b(costier\w*|coast\w*)\b") and has(r"\b(erosion\w*|ripasciment\w*|adapt\w*|adattament\w*)\b"):
        bonus += 1
    if has(r"\bmarin\w*\b") and has(r"\b(pollution|litter|microplastic\w*|inquinament\w*|rifiut\w*)\b"):
        bonus += 1

    score = (3 * hit_core) + (1 * hit_ext) + bonus

    if score <= 0:
        blue_class = "NON_BLUE"
    elif hit_core and hit_ext:
        blue_class = "MIXED"
    elif hit_core:
        blue_class = "CORE"
    else:
        blue_class = "EXTENDED"

    return score, hit_core, hit_ext, bonus, blue_class


def classify_funding_type(call_acronym: Any, project_acronym: Any) -> str:
    def first_token(s: str) -> str:
        s = (s or "").strip().upper()
        if not s:
            return ""
        return s.split("-", 1)[0].strip()

    c = first_token(str(call_acronym))
    p = first_token(str(project_acronym))
    token = c or p

    if token in {"H2020", "HORIZON"}:
        return "HORIZON"
    if token == "LIFE":
        return "LIFE"
    if token == "CEF":
        return "CEF"
    if token.startswith("EMFF") or token == "EMFAF":
        return "EMFAF/EMFF"
    if token in {"INNOVFUND", "INNOVATIONFUND", "INNOVATION_FUND"}:
        return "INNOVATION_FUND"

    return token if token else "OTHER"


def safe_float(x: Any) -> float:
    try:
        if pd.isna(x):
            return 0.0
        return float(x)
    except Exception:
        return 0.0


def compute_tables(
    xlsx_path: str,
    threshold: int = 2,
    out_all_classified: Optional[str] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    df = pd.read_excel(xlsx_path, sheet_name=0)

    col_region = "Participant NUTS 2 Name"
    col_project = "Project acronym"
    col_title = "Project title"
    col_call = "Call acronym"
    col_eu = "EU contribution"

    for c in [col_region, col_project, col_title, col_call, col_eu]:
        if c not in df.columns:
            raise ValueError(f"Colonna mancante nel file: {c}")

    df["_REGION_NAME"] = df[col_region].apply(norm_region_name)
    df["_COD_REGIONE"] = df["_REGION_NAME"].map(REGION_CODE)
    df = df[df["_COD_REGIONE"].notna()].copy()

    df["_EU"] = df[col_eu].apply(safe_float)
    df["_FUNDING_TYPE"] = df.apply(lambda r: classify_funding_type(r[col_call], r[col_project]), axis=1)

    # testo Blue
    df["_TEXT"] = (
        df[col_title].fillna("").astype(str) + " " +
        df[col_call].fillna("").astype(str) + " " +
        df[col_project].fillna("").astype(str)
    )

    scores = df["_TEXT"].apply(blue_score_and_class)
    df["_BLUE_SCORE"] = scores.apply(lambda x: x[0])
    df["_HIT_CORE"] = scores.apply(lambda x: x[1])
    df["_HIT_EXT"] = scores.apply(lambda x: x[2])
    df["_HIT_BONUS"] = scores.apply(lambda x: x[3])
    df["BLUE_CLASS"] = scores.apply(lambda x: x[4])

    df["_IS_BLUE"] = df["_BLUE_SCORE"] >= threshold

    # DEDUPE per conteggio corretto per regione: (regione, progetto)
    dedup = df.sort_values("_EU", ascending=False).drop_duplicates(subset=["_COD_REGIONE", col_project]).copy()

    # EU Blue a livello regione: somma EU solo per righe Blue
    def sum_blue(series):
        idxs = series.index
        return float(series[dedup.loc[idxs, "_IS_BLUE"]].sum())

    # ===== Tabella per regione (con breakdown classi) =====
    reg = dedup.groupby(["_COD_REGIONE", "_REGION_NAME"], as_index=False).agg(
        progetti_totali=(col_project, "nunique"),
        finanziamenti_totali=("_EU", "sum"),
        progetti_blue=("_IS_BLUE", "sum"),
        finanziamenti_blue=("_EU", sum_blue),
        progetti_blue_core=("BLUE_CLASS", lambda s: int((s == "CORE").sum())),
        progetti_blue_extended=("BLUE_CLASS", lambda s: int((s == "EXTENDED").sum())),
        progetti_blue_mixed=("BLUE_CLASS", lambda s: int((s == "MIXED").sum())),
    )
    reg = reg.rename(columns={"_COD_REGIONE": "COD_REGIONE", "_REGION_NAME": "DEN_REGIONE"}).sort_values("COD_REGIONE")

    # ===== Totali Italia (dedupe per progetto) =====
    it_dedup = df.sort_values("_EU", ascending=False).drop_duplicates(subset=[col_project]).copy()
    italy = {
        "progetti_totali": int(it_dedup[col_project].nunique()),
        "finanziamenti_totali": float(it_dedup["_EU"].sum()),
        "progetti_blue": int(it_dedup["_IS_BLUE"].sum()),
        "finanziamenti_blue": float(it_dedup.loc[it_dedup["_IS_BLUE"], "_EU"].sum()),
    }

    it_share_fin = (italy["finanziamenti_blue"] / italy["finanziamenti_totali"]) if italy["finanziamenti_totali"] else 0.0
    it_share_prj = (italy["progetti_blue"] / italy["progetti_totali"]) if italy["progetti_totali"] else 0.0

    reg["quota_blue_fin"] = reg["finanziamenti_blue"] / reg["finanziamenti_totali"].replace({0: np.nan})
    reg["quota_blue_prj"] = reg["progetti_blue"] / reg["progetti_totali"].replace({0: np.nan})
    reg["indice_specializzazione_blue_fin"] = reg["quota_blue_fin"] / (it_share_fin if it_share_fin else np.nan)
    reg["indice_specializzazione_blue_prj"] = reg["quota_blue_prj"] / (it_share_prj if it_share_prj else np.nan)

    # ===== Tabella regione x funding type =====
    rft = dedup.groupby(["_COD_REGIONE", "_REGION_NAME", "_FUNDING_TYPE"], as_index=False).agg(
        progetti_totali=(col_project, "nunique"),
        finanziamenti_totali=("_EU", "sum"),
        progetti_blue=("_IS_BLUE", "sum"),
        finanziamenti_blue=("_EU", sum_blue),
        progetti_blue_core=("BLUE_CLASS", lambda s: int((s == "CORE").sum())),
        progetti_blue_extended=("BLUE_CLASS", lambda s: int((s == "EXTENDED").sum())),
        progetti_blue_mixed=("BLUE_CLASS", lambda s: int((s == "MIXED").sum())),
    )
    rft = rft.rename(columns={"_COD_REGIONE": "COD_REGIONE", "_REGION_NAME": "DEN_REGIONE", "_FUNDING_TYPE": "FUNDING_TYPE"})
    rft = rft.sort_values(["COD_REGIONE", "FUNDING_TYPE"])

    # ===== Export audit (tutti i record classificati, facoltativo) =====
    if out_all_classified:
        # utile per controllare: per ogni riga partecipante, score e classe
        df_out = df[[
            col_project, col_title, col_call, col_region,
            "_COD_REGIONE", "_FUNDING_TYPE", "_EU",
            "_BLUE_SCORE", "_HIT_CORE", "_HIT_EXT", "_HIT_BONUS", "BLUE_CLASS", "_IS_BLUE"
        ]].rename(columns={
            "_COD_REGIONE": "COD_REGIONE",
            "_FUNDING_TYPE": "FUNDING_TYPE",
            "_EU": "EU_CONTRIBUTION",
            "_IS_BLUE": "IS_BLUE"
        })
        df_out.to_csv(out_all_classified, index=False, encoding="utf-8")

    return reg, rft, italy


def main():
    ap = argparse.ArgumentParser(description="Blue Growth su CINEA_ITALIA.xlsx (v2: include classificazione CORE/EXT/MIXED).")
    ap.add_argument("--xlsx", required=True, help="Percorso al file Excel CINEA (Italia)")
    ap.add_argument("--threshold", type=int, default=2,
                    help="Soglia Blue score (1 inclusivo, 2 bilanciato, 3 molto preciso)")
    ap.add_argument("--out-regions", default="cinea_blue_by_region_v2.csv", help="Output CSV tabella regioni")
    ap.add_argument("--out-region-funding", default="cinea_blue_by_region_funding_v2.csv",
                    help="Output CSV tabella regione x funding type")
    ap.add_argument("--out-audit", default=None,
                    help="(Opzionale) CSV con tutti i record classificati (audit)")
    ap.add_argument("--focus-puglia", action="store_true", help="Stampa focus Puglia (COD_REGIONE=016)")
    args = ap.parse_args()

    reg, rft, italy = compute_tables(args.xlsx, threshold=args.threshold, out_all_classified=args.out_audit)

    reg.to_csv(args.out_regions, index=False, encoding="utf-8")
    rft.to_csv(args.out_region_funding, index=False, encoding="utf-8")

    print("\n=== TOTALE ITALIA (dedupe per progetto) ===")
    print(f"Progetti: {italy['progetti_totali']}")
    print(f"Finanziamenti totali (€): {italy['finanziamenti_totali']:.2f}")
    print(f"Progetti Blue: {italy['progetti_blue']}")
    print(f"Finanziamenti Blue (€): {italy['finanziamenti_blue']:.2f}")

    print(f"\nOutput regioni: {args.out_regions}")
    print(f"Output regione x funding: {args.out_region_funding}")
    if args.out_audit:
        print(f"Output audit: {args.out_audit}")

    if args.focus_puglia:
        puglia = reg[reg["COD_REGIONE"] == "016"]
        print("\n=== FOCUS PUGLIA (COD_REGIONE=016) ===")
        print(puglia.to_string(index=False) if not puglia.empty else "Puglia non trovata.")

        puglia_ft = rft[rft["COD_REGIONE"] == "016"]
        print("\n=== PUGLIA per FUNDING_TYPE ===")
        print(puglia_ft.to_string(index=False) if not puglia_ft.empty else "Nessuna riga funding per Puglia.")

    print("")


if __name__ == "__main__":
    main()