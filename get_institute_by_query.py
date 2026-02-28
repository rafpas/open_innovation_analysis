import requests
import pandas as pd
import json
import time

# Configurazione
API_URL = "https://api.openalex.org/works?filter=title_and_abstract.search:%22blue+economy%22+OR+%22blue+growth%22+OR+%22ocean+economy%22+OR+%22marine+economy%22+OR+%22economia+blu%22+OR+%22crescita+blu%22+OR+%22crescita+del+blu%22+OR+fisheries+OR+fishing+OR+aquaculture+OR+mariculture+OR+%22fish+farming%22+OR+seafood+OR+%22marine+biotechnology%22+OR+microalgae+OR+macroalgae+OR+seaweed+OR+algae+OR+%22offshore+wind%22+OR+%22marine+renewable+energy%22+OR+%22wave+energy%22+OR+%22tidal+energy%22+OR+%22blue+energy%22+OR+desalination+OR+%22seawater+desalination%22+OR+%22marine+spatial+planning%22+OR+%22blue+carbon%22+OR+seagrass+OR+posidonia+OR+benthic+OR+%22marine+ecology%22+OR+%22marine+biodiversity%22+OR+%22maritime+transport%22+OR+shipping+OR+%22port+infrastructure%22+OR+shipbuilding+OR+%22ship+repair%22+OR+%22naval+architecture%22+OR+boatbuilding+OR+yacht*+OR+%22coastal+management%22+OR+%22coastal+erosion%22+OR+shoreline+OR+%22coastal+zone%22+OR+%22coastal+tourism%22+OR+%22marine+tourism%22+OR+%22nautical+tourism%22+OR+%22cruise+tourism%22+OR+%22microplastic*%22+OR+%22marine+littering%22+OR+%22marine+pollution%22+OR+%22port%22,authorships.countries:IT,publication_year:2014-2024,authorships.institutions.lineage:i68618741%7Ci142910587%7Ci106296451%7Ci5561750%7Ci4210108634%7Ci4210166808%7Ci4210144761%7Ci4210099368%7Ci4210148743%7Ci4210131270%7Ci4210117053%7Ci4210122493,authorships.institutions.lineage:!i4210155236&page=1&per_page=200"

# Dizionario per evitare chiamate API duplicate per lo stesso istituto
institution_cache = {}

def get_institution_name(inst_id):
    """Esegue una GET per recuperare il nome dell'istituto dato l'ID OpenAlex."""
    if not inst_id: return "Unknown"
    if inst_id in institution_cache:
        return institution_cache[inst_id]
    
    print(f"Recupero dettagli per: {inst_id}...")
    try:
        # L'ID è solitamente nel formato https://openalex.org/I12345
        response = requests.get(inst_id)
        if response.status_code == 200:
            data = response.json()
            name = data.get('display_name', 'Nome non trovato')
            institution_cache[inst_id] = name
            return name
        else:
            return "Errore API"
    except Exception as e:
        return f"Errore: {str(e)}"

def main():
    print("Avvio recupero lavori da OpenAlex...")
    response = requests.get(API_URL)
    if response.status_code != 200:
        print("Errore nella query principale.")
        return

    works = response.json().get('results', [])
    processed_data = []

    for work in works:
        work_title = work.get('display_name')
        work_id = work.get('id')
        publication_year = work.get('publication_year')
        
        # Estraiamo gli istituti dagli autori
        work_institutions = []
        for authorship in work.get('authorships', []):
            for inst in authorship.get('institutions', []):
                inst_id = inst.get('id')
                # Facciamo la GET per ogni ID (sfruttando la cache interna)
                inst_name = get_institution_name(inst_id)
                
                work_institutions.append({
                    "id": inst_id,
                    "name": inst_name
                })
        
        processed_data.append({
            "work_id": work_id,
            "title": work_title,
            "year": publication_year,
            "institutions": work_institutions
        })

    # 1. Creazione JSON Complessivo
    with open('risultati_openalex.json', 'w', encoding='utf-8') as f:
        json.dump(processed_data, f, indent=4, ensure_ascii=False)
    
    # 2. Creazione Tabella (Flattening dei dati)
    # Creiamo una riga per ogni associazione Lavoro-Istituto
    table_rows = []
    for item in processed_data:
        for inst in item['institutions']:
            table_rows.append({
                "Titolo Lavoro": item['title'],
                "Anno": item['year'],
                "ID Istituto": inst['id'],
                "Nome Istituto": inst['name']
            })
    
    df = pd.DataFrame(table_rows)
    df.to_csv('tabella_istituti.csv', index=False, encoding='utf-8-sig')
    
    print("\n--- Elaborazione Completata ---")
    print(f"Lavori processati: {len(processed_data)}")
    print(f"Istituti unici trovati: {len(institution_cache)}")
    print("File salvati: 'risultati_openalex.json' e 'tabella_istituti.csv'")

if __name__ == "__main__":
    main()