import os
import requests
from dotenv import load_dotenv

# Carrega a chave
load_dotenv()
CHAVE = os.getenv("GEMINI_API_KEY")

def listar_modelos():
    if not CHAVE:
        print("❌ ERRO: Chave não encontrada no .env")
        return

    print("📡 Conectando ao Google para listar modelos disponíveis...")
    
    url = "https://generativelanguage.googleapis.com/v1beta/models"
    
    try:
        response = requests.get(url, headers={"x-goog-api-key": CHAVE}, timeout=30)
        dados = response.json()
        
        if 'models' in dados:
            print("\n✅ MODELOS DISPONÍVEIS PARA SUA CHAVE:")
            print("="*40)
            encontrou_algum = False
            for modelo in dados['models']:
                # Filtra apenas modelos que geram texto (generateContent)
                if "generateContent" in modelo['supportedGenerationMethods']:
                    nome_limpo = modelo['name'].replace("models/", "")
                    print(f"🔹 {nome_limpo}")
                    encontrou_algum = True
            print("="*40)
            
            if encontrou_algum:
                print("\n👉 DICA: Para trocar de modelo, coloque GEMINI_MODEL=nome no arquivo .env")
            else:
                print("⚠️ Nenhum modelo de geração de texto encontrado.")
        else:
            print(f"❌ Erro ao listar: {dados}")

    except Exception as e:
        print(f"Erro de conexão: {e}")

if __name__ == "__main__":
    listar_modelos()