#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import csv
import re
from typing import Dict, Any, Optional, List, Tuple

import pandas as pd
import numpy as np


# =========================
# 1) DIZIONARIO IT/EN (CORE + EXTENDED)
# =========================

# CORE = segnali forti, quasi sempre "Blue"
CORE_PATTERNS = [
    # Economia del mare (esplicito)
    r"\bblue\s+growth\b",
    r"\bblue\s+economy\b",
    r"\beconomia\s+blu\b",
    r"\bcrescita\s+blu\b",
    r"\beconomia\s+del\s+mare\b",
    r"\bfiliera\s+del\s+mare\b",
    r"\bcluster\s+marittim\w*\b",

    # Pesca / acquacoltura
    r"\bpesca\b",
    r"\bittic\w*\b",                 # ittico, ittica, ittici...
    r"\brisor\w*\s+alieutic\w*\b",
    r"\bacquacoltur\w*\b",
    r"\bmaricoltur\w*\b",
    r"\bmitilicoltur\w*\b",
    r"\bmolluschicoltur\w*\b",
    r"\ballevament\w*\s+ittic\w*\b",

    # Porti / marittimo / navale
    r"\bport\w*\b",                  # porto, portuale, portualità...
    r"\blogistic\w*\s+portual\w*\b",
    r"\binfrastruttur\w*\s+portual\w*\b",
    r"\bdragagg\w*\b",
    r"\bdarsen\w*\b",
    r"\bwaterfront\b",
    r"\btrasport\w*\s+marittim\w*\b",
    r"\bnavigazion\w*\b",
    r"\bshipping\b",
    r"\bcantieristic\w*\b",
    r"\bnaval\w*\b",
    r"\bnautic\w*\b",
    r"\byacht\w*\b",

    # Energie marine / offshore
    r"\beolic\w*\s+offshore\b",
    r"\boffshore\s+wind\b",
    r"\benergi\w*\s+marin\w*\b",
    r"\bwave\s+energy\b",
    r"\btidal\s+energy\b",
    r"\benergi\w*\s+delle\s+onde\b",
    r"\benergi\w*\s+da\s+mare\w*\b",

    # Biotech / alghe / desalinizzazione
    r"\bbiotecnolog\w*\s+marin\w*\b",
    r"\bmicroalg\w*\b",
    r"\bmacroalg\w*\b",
    r"\balgh\w*\b",
    r"\bseaweed\b",
    r"\bdesalinizzazion\w*\b",
    r"\bdisalazion\w*\b",
]

# EXTENDED = segnali “policy” (molti progetti Blue in OC stanno qui)
EXTENDED_PATTERNS = [
    # Governance e pianificazione costiera
    r"\bgestion\w*\s+costier\w*\b",
    r"\bpian\w*\s+costier\w*\b",
    r"\bfasci\w*\s+costier\w*\b",
    r"\bzone\s+costier\w*\b",
    r"\bspazio\s+marittim\w*\b",
    r"\bmarine\s+spatial\s+planning\b",

    # Erosione / difesa costa / adattamento climatico
    r"\berosion\w*\s+costier\w*\b",
    r"\bdifesa\s+della\s+costa\b",
    r"\bripasciment\w*\b",
    r"\bsistem\w*\s+dun\w*\b",
    r"\badattament\w*\s+climatic\w*\b.*\bcostier\w*\b",
    r"\bprotezione\s+civile\b.*\bcostier\w*\b",

    # Ecosistemi marini/costieri, biodiversità, AMP
    r"\becosistem\w*\s+marin\w*\b",
    r"\bhabitat\w*\s+marin\w*\b",
    r"\bbiodiversit\w*\s+marin\w*\b",
    r"\bare\w*\s+marin\w*\s+protett\w*\b",
    r"\bamp\b",  # acronimo usato spesso (attenzione: gestito con contesto sotto)
    r"\bposidoni\w*\b",
    r"\bprateri\w*\s+di\s+posidoni\w*\b",
    r"\bseagrass\b",
    r"\bblue\s+carbon\b",
    r"\bcarbonio\s+blu\b",

    # Inquinamento marino / plastiche / rifiuti in mare
    r"\binquinament\w*\s+marin\w*\b",
    r"\bmarine\s+pollution\b",
    r"\brifiut\w*\s+marin\w*\b",
    r"\blitter\w*\b",
    r"\bplastic\w*\b.*\bmar\w*\b",
    r"\bmicroplastic\w*\b",

    # Turismo nautico/costiero
    r"\bturism\w*\s+nautic\w*\b",
    r"\bturism\w*\s+costier\w*\b",
    r"\bport\w*\s+turistic\w*\b",
    r"\bcrocier\w*\b",
]

CORE_RX = re.compile("|".join(f"(?:{p})" for p in CORE_PATTERNS), flags=re.IGNORECASE)
EXT_RX = re.compile("|".join(f"(?:{p})" for p in EXTENDED_PATTERNS), flags=re.IGNORECASE)

# =========================
# 3bis) ESCLUSIONI (rumore idrico non-blue)
# =========================

NEGATIVE_PATTERNS = [
    # idrico/potabile/irriguo
    r"\bidropotabil\w*\b",
    r"\bacqua\s+potabil\w*\b",
    r"\bpotabilizzazion\w*\b",
    r"\badduttric\w*\b",
    r"\bacquedott\w*\b",

    r"\birrig\w*\b",
    r"\bconsorzi\w*\s+di\s+bonific\w*\b",
    r"\bbonific\w*\b.*\birrig\w*\b",

    # invasi/serbatoi/dighe (tipicamente inland)
    r"\bserbato\w*\b",
    r"\binvas\w*\b",
    r"\bdig\w*\b",
    r"\bvasc\w*\b.*\baccumul\w*\b",
]

NEG_RX = re.compile("|".join(f"(?:{p})" for p in NEGATIVE_PATTERNS), flags=re.IGNORECASE)

# Se c’è contesto marino/costiero o dissalazione/depurazione a mare, NON escludere
BLUE_WATER_CONTEXT = re.compile(
    r"(desalinizzazion\w*|disalazion\w*|dissal\w*|"
    r"mare\b|marin\w*|costier\w*|litor\w*|"
    r"scarich\w*.*mare|depurator\w*.*mare|"
    r"acque\s+di\s+balneazion\w*|"
    r"depurazion\w*|reflui|fognatur\w*|collettor\w*)",
    flags=re.IGNORECASE
)
# Contesti per disambiguare pattern "corti" (es. AMP)
AMP_CONTEXT_RX = re.compile(r"(are\w*\s+marin\w*\s+protett\w*|ecosistem\w*\s+marin\w*|biodiversit\w*\s+marin\w*|habitat\w*\s+marin\w*)",
                            flags=re.IGNORECASE)


# =========================
# 2) NORMALIZZAZIONI
# =========================

def parse_region_code(raw: Any) -> Optional[str]:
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


def is_text_col(colname: str) -> bool:
    """Heuristica: colonne testuali tipiche OC + fallback su stringhe."""
    c = colname.upper()
    # text_hints = [
    #     "TITOLO", "SINTESI", "DESCRIZ", "OBIETTIV", "NOTE", "DETTAGL",
    #     "CUP", "PROGRAM", "ASSE", "AZIONE", "INTERVENTO",
    #     "TEM", "SETTORE", "NATURA", "TIPOLOG", "LOCALIZZ", "COMUNE", "PROVINCIA",
    #     "BENEFICIAR", "SOGGETT", "ATTUAT", "AMMINISTRAZ",
    #     "FONDO", "LINEA", "MISURA",
    # ]
    text_hints = [
        "TITOLO", "SINTESI"
    ]
    return any(h in c for h in text_hints)


def build_text(row: List[str], header: List[str], idx: Dict[str, int]) -> str:
    """Concatena *tutte* le colonne potenzialmente testuali che esistono nel file."""
    parts = []
    for i, col in enumerate(header):
        if is_text_col(col):
            v = row[i].strip()
            if v:
                parts.append(v)
    return " ".join(parts)


# =========================
# 3) CLASSIFICAZIONE BLUE (SCORING)
# =========================

def blue_score(text: str) -> Tuple[int, Dict[str, int]]:
    """
    Punteggio:
    - match CORE: +3 (forte)
    - match EXT: +1 (policy)
    - bonus co-occorrenza: +1 se compaiono coppie che rafforzano la lettura Blue
    """
    t = text.lower()
    score = 0
    hits = {"core": 0, "extended": 0, "bonus": 0}

    core_m = CORE_RX.search(t)
    ext_m = EXT_RX.search(t)
    
    # --- filtro rumore idrico inland: se matcha NEG ma NON c'è contesto marino/depurazione/dissalazione
    if NEG_RX.search(t) and not BLUE_WATER_CONTEXT.search(t):
        return 0, {"core": 0, "extended": 0, "bonus": 0}
    
    if core_m:
        score += 3
        hits["core"] = 1
    if ext_m:
        # disambiguazione AMP: se compare "amp" da solo senza contesto, non contare
        if re.search(r"\bamp\b", t) and not AMP_CONTEXT_RX.search(t):
            # lasciare EXT non conteggiato se l'unico match è "amp"
            # (semplice euristica: rimuove falsi positivi su sigle)
            # Se EXT trova anche altro oltre AMP, resta valido comunque.
            ext_only_amp = bool(re.fullmatch(r".*\bamp\b.*", t)) and not re.search(
                r"(are\w*\s+marin\w*\s+protett\w*|ecosistem\w*\s+marin\w*|biodiversit\w*\s+marin\w*|habitat\w*\s+marin\w*|posidoni\w*|microplastic\w*|erosion\w*|costier\w*)",
                t
            )
            if not ext_only_amp:
                score += 1
                hits["extended"] = 1
        else:
            score += 1
            hits["extended"] = 1

    # Bonus co-occorrenza (aumenta recall senza perdere troppo in precisione)
    def has(pat): return bool(re.search(pat, t, flags=re.IGNORECASE))

    # porto + (logistica/infrastrutture/darsena/dragaggio)
    if has(r"\bport\w*\b") and has(r"\b(logistic\w*|infrastruttur\w*|dragagg\w*|darsen\w*|intermodal\w*)\b"):
        score += 1
        hits["bonus"] += 1

    # costa/costiero + (erosione/ripascimento/adattamento)
    if has(r"\bcostier\w*\b") and has(r"\b(erosion\w*|ripasciment\w*|adattament\w*|dun\w*)\b"):
        score += 1
        hits["bonus"] += 1

    # marino + (ecosistemi/biodiversità/inquinamento/plastiche)
    if has(r"\bmarin\w*\b") and has(r"\b(ecosistem\w*|biodiversit\w*|inquinament\w*|microplastic\w*|rifiut\w*)\b"):
        score += 1
        hits["bonus"] += 1

    return score, hits


def is_blue(text: str, threshold: int) -> bool:
    score, _ = blue_score(text)
    return score >= threshold


# =========================
# 4) COMPUTE STATS
# =========================

def compute_stats(
    csv_path: str,
    threshold: int = 2,
    amount_col_preference=("OC_FINANZ_TOT_PUB_NETTO", "FINANZ_TOTALE_PUBBLICO", "OC_COSTO_COESIONE"),
    deduplicate: bool = True,
    save_blue_projects: Optional[str] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any], str]:
    with open(csv_path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=";", quotechar='"', skipinitialspace=True)

        raw_header = next(reader)
        header = [re.sub(r"\s+", " ", h.replace("\ufeff", "").strip().strip('"')) for h in raw_header]
        idx = {name: i for i, name in enumerate(header)}

        # colonne minime
        for col in ["COD_LOCALE_PROGETTO", "COD_REGIONE", "DEN_REGIONE"]:
            if col not in idx:
                raise ValueError(f"Colonna obbligatoria mancante: {col}")

        # colonna importo
        amount_col = None
        for c in amount_col_preference:
            if c in idx:
                amount_col = c
                break
        if amount_col is None:
            raise ValueError(f"Nessuna colonna importo trovata. Cercavo una tra: {amount_col_preference}")

        seen = set()
        agg: Dict[str, Dict[str, Any]] = {}
        italy = dict(
            progetti_totali=0,
            finanziamenti_totali=0.0,
            progetti_blue=0,
            finanziamenti_blue=0.0,
        )

        blue_rows = []

        for r in reader:
            if not r or all(not x.strip() for x in r):
                continue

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

            text = build_text(r, header, idx)
            score, hits = blue_score(text)
            blue = score >= threshold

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
            if blue:
                a["progetti_blue"] += 1
                a["finanziamenti_blue"] += amount

            italy["progetti_totali"] += 1
            italy["finanziamenti_totali"] += amount
            if blue:
                italy["progetti_blue"] += 1
                italy["finanziamenti_blue"] += amount

            if save_blue_projects and blue:
                blue_rows.append({
                    "COD_LOCALE_PROGETTO": project_id,
                    "COD_REGIONE": reg_code,
                    "DEN_REGIONE": reg_name,
                    amount_col: amount,
                    "blue_score": score,
                    "hit_core": hits["core"],
                    "hit_extended": hits["extended"],
                    "hit_bonus": hits["bonus"],
                    "text_preview": (text[:300] + "…") if len(text) > 300 else text
                })

    out = pd.DataFrame(list(agg.values())).sort_values("COD_REGIONE")

    # Quote Italia
    it_blue_share_fin = (italy["finanziamenti_blue"] / italy["finanziamenti_totali"]) if italy["finanziamenti_totali"] else 0.0
    it_blue_share_prj = (italy["progetti_blue"] / italy["progetti_totali"]) if italy["progetti_totali"] else 0.0

    # Quote regione + LQ
    out["quota_blue_fin"] = out["finanziamenti_blue"] / out["finanziamenti_totali"].replace({0: np.nan})
    out["quota_blue_prj"] = out["progetti_blue"] / out["progetti_totali"].replace({0: np.nan})

    out["indice_specializzazione_blue_fin"] = out["quota_blue_fin"] / (it_blue_share_fin if it_blue_share_fin else np.nan)
    out["indice_specializzazione_blue_prj"] = out["quota_blue_prj"] / (it_blue_share_prj if it_blue_share_prj else np.nan)

    if save_blue_projects:
        pd.DataFrame(blue_rows).to_csv(save_blue_projects, index=False, encoding="utf-8")

    return out, italy, amount_col


# =========================
# 5) CLI
# =========================

def main():
    ap = argparse.ArgumentParser(description="Blue Growth su CSV OpenCoesione (v2: dizionario IT + scoring + multi-colonna).")
    ap.add_argument("--csv", required=True, help="Percorso al file CSV OpenCoesione")
    ap.add_argument("--out", default="blue_growth_by_region_v2.csv", help="Output CSV statistiche per regione")
    ap.add_argument("--threshold", type=int, default=2,
                    help="Soglia blue_score (consigliato: 2 = bilanciato; 1 = molto inclusivo; 3 = molto preciso)")
    ap.add_argument("--no-dedupe", action="store_true", help="Non deduplicare per COD_LOCALE_PROGETTO")
    ap.add_argument("--focus-puglia", action="store_true", help="Stampa focus Puglia (COD_REGIONE=016)")
    ap.add_argument("--save-blue-projects", default=None,
                    help="Se valorizzato, salva un CSV con i progetti classificati Blue + score e preview testo")

    args = ap.parse_args()

    table, italy, amount_col = compute_stats(
        args.csv,
        threshold=args.threshold,
        deduplicate=not args.no_dedupe,
        save_blue_projects=args.save_blue_projects,
    )

    # Ordino per specializzazione su €
    table_sorted = table.sort_values("indice_specializzazione_blue_fin", ascending=False)
    table_sorted.to_csv(args.out, index=False, encoding="utf-8")

    it_share_fin = (italy["finanziamenti_blue"] / italy["finanziamenti_totali"]) if italy["finanziamenti_totali"] else 0.0
    it_share_prj = (italy["progetti_blue"] / italy["progetti_totali"]) if italy["progetti_totali"] else 0.0

    print("\n=== PARAMETRI ===")
    print(f"CSV: {args.csv}")
    print(f"Colonna importo usata: {amount_col}")
    print(f"Soglia score: {args.threshold}")

    print("\n=== TOTALE ITALIA ===")
    print(f"Progetti: {italy['progetti_totali']:,}".replace(",", "."))
    print(f"Finanziamenti totali (€): {italy['finanziamenti_totali']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    print(f"Progetti Blue: {italy['progetti_blue']:,}".replace(",", "."))
    print(f"Finanziamenti Blue (€): {italy['finanziamenti_blue']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."))
    print(f"Quota Blue su €: {it_share_fin:.4%}")
    print(f"Quota Blue su # progetti: {it_share_prj:.4%}")

    cols = [
        "COD_REGIONE", "DEN_REGIONE",
        "progetti_totali", "finanziamenti_totali",
        "progetti_blue", "finanziamenti_blue",
        "quota_blue_fin", "indice_specializzazione_blue_fin",
    ]
    print("\n=== REGIONI (LQ Blue su €) ===")
    print(table_sorted[cols].to_string(index=False))

    if args.focus_puglia:
        puglia = table[table["COD_REGIONE"] == "016"]
        print("\n=== FOCUS PUGLIA (COD_REGIONE=016) ===")
        if puglia.empty:
            print("Nessun record per Puglia nel file (dopo il filtro sui codici regione).")
        else:
            print(puglia[cols + ["quota_blue_prj", "indice_specializzazione_blue_prj"]].to_string(index=False))

    if args.save_blue_projects:
        print(f"\nProgetti Blue salvati in: {args.save_blue_projects}")

    print(f"\nOutput regioni salvato in: {args.out}\n")


if __name__ == "__main__":
    main()