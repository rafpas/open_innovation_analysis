import json
import requests
import time

def get_enhanced_institutions(input_file, output_file):
    # Carica il file originale
    with open(input_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Estrae gli ID OpenAlex (es. I9360294)
    ids = [item['key'].split('/')[-1] for item in data['group_by']]
    
    structured_data = []
    batch_size = 50 # Limite consigliato per filtri batch
    
    print(f"Inizio elaborazione di {len(ids)} istituzioni...")

    for i in range(0, len(ids), batch_size):
        batch_ids = ids[i:i + batch_size]
        filter_str = "|".join(batch_ids)
        
        # Includiamo 'type' e i dettagli di 'geo'
        url = f"https://api.openalex.org/institutions?filter=openalex:{filter_str}&select=id,display_name,type,geo"
        
        try:
            response = requests.get(url)
            if response.status_code == 200:
                results = response.json().get('results', [])
                for res in results:
                    geo = res.get("geo", {})
                    structured_data.append({
                        "id": res.get("id"),
                        "name": res.get("display_name"),
                        "type": res.get("type"), # Tipo di ente (es. Education)
                        "city": geo.get("city"),
                        "region": geo.get("region"),
                        "country": geo.get("country"),
                        "latitude": geo.get("latitude"), # Coordinate GPS
                        "longitude": geo.get("longitude")
                    })
            else:
                print(f"Errore nel batch {i}: {response.status_code}")
            
            time.sleep(0.1) # Rispetto dei limiti di velocità dell'API
            
        except Exception as e:
            print(f"Errore durante la richiesta: {e}")

    # Salva il file finale
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(structured_data, f, indent=4, ensure_ascii=False)
    
    print(f"Completato! Dati salvati in {output_file}")

# Esecuzione
get_enhanced_institutions('institutions.json', 'institutions_full_details.json')